"""Verify `[permissions.macos]` handling in `cargo xtask bundle` on Linux and Windows."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile


XTASK_LIFECYCLE = "info,yard_build_config=debug,xtask=debug"
LINUX_STEPS = ("stages", "build", "icon", "bundle", "archive")
WINDOWS_STEPS = ("stages", "build", "icon", "bundle", "installer", "zip")
BUNDLE_STEP_LINES = frozenset((*LINUX_STEPS, *WINDOWS_STEPS))
NOTICES = ("VSCode-NOTICE", "Fonts-NOTICE", "Lilex-OFL.txt", "Lucide-NOTICE")
FORBIDDEN_PACKAGE_PATH_PARTS = (".plist", ".lproj", "infoplist.strings", "entitlements")
MACOS_PERMISSION_TOKENS = (
    "NSCameraUsageDescription",
    "NSMicrophoneUsageDescription",
    "CFBundleDevelopmentRegion",
    "com.apple.security.device.camera",
    "com.apple.security.device.audio-input",
)
DIAGNOSTIC_ERROR_RE = re.compile(r"^\S+\s+ERROR\s+\[", re.MULTILINE)
COMPILING_LINE_RE = re.compile(r"^\s*Compiling\s+(\S+)", re.MULTILINE)
ICON_LINE_RE = re.compile(r'^icon\s*=\s*"([^"]+)"\s*$', re.MULTILINE)


@dataclass(frozen=True)
class RefusalFixture:
    label: str
    expected_field: str
    extra_toml: str
    planted_markers: tuple[str, ...]


REFUSAL_FIXTURES = (
    RefusalFixture(
        label="empty-description",
        expected_field="permissions.macos.usage_descriptions.NSCameraUsageDescription",
        extra_toml=(
            "# os-permissions-refused-empty-comment-39104\n"
            "[permissions.macos.usage_descriptions]\n"
            'NSCameraUsageDescription = ""\n'
            'NSMicrophoneUsageDescription = "Planted refusal microphone description 84729."\n'
        ),
        planted_markers=(
            "Planted refusal microphone description 84729.",
            "os-permissions-refused-empty-comment-39104",
        ),
    ),
    RefusalFixture(
        label="undescribed-resource",
        expected_field="permissions.macos.resource_access",
        extra_toml=(
            "# os-permissions-refused-resource-comment-61209\n"
            "[permissions.macos]\n"
            'resource_access = ["audio_input"]\n'
            "\n"
            "[permissions.macos.usage_descriptions]\n"
            'NSCameraUsageDescription = "Planted refusal camera description 52913."\n'
        ),
        planted_markers=(
            "Planted refusal camera description 52913.",
            "os-permissions-refused-resource-comment-61209",
        ),
    ),
)

VALID_SECTION = (
    "# os-permissions-valid-comment-51823\n"
    "[permissions.macos]\n"
    'development_region = "en"\n'
    'resource_access = ["camera", "audio_input"]\n'
    "\n"
    "[permissions.macos.usage_descriptions]\n"
    'NSCameraUsageDescription = "Planted camera usage description 61942 for notes."\n'
    'NSMicrophoneUsageDescription = "Planted microphone usage description 73518 for voice memos."\n'
    "\n"
    "[permissions.macos.localizations.vi]\n"
    'NSCameraUsageDescription = "Chụp ảnh thử nghiệm 82641 để đính kèm ghi chú."\n'
    'NSMicrophoneUsageDescription = "Ghi âm thử nghiệm 94017 cho ghi chú thoại."\n'
)

VALID_MARKERS = (
    "Planted camera usage description 61942 for notes.",
    "Planted microphone usage description 73518 for voice memos.",
    "Chụp ảnh thử nghiệm 82641 để đính kèm ghi chú.",
    "Ghi âm thử nghiệm 94017 cho ghi chú thoại.",
    "os-permissions-valid-comment-51823",
)


def host_system():
    if os.name == "nt":
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    raise RuntimeError(f"os-permissions runner checks support Linux and Windows only (got {sys.platform})")


def host_arch():
    machine = platform.machine().lower()
    mapping = {
        "x86_64": "x86_64",
        "amd64": "x86_64",
        "aarch64": "aarch64",
        "arm64": "aarch64",
    }
    if machine not in mapping:
        raise RuntimeError(f"Unsupported architecture {machine!r}")
    return mapping[machine]


def target_dir_for(source, env=None):
    environ = os.environ if env is None else env
    raw = (environ.get("CARGO_TARGET_DIR") or "").strip()
    if not raw:
        return (Path(source) / "target").resolve()
    path = Path(raw)
    if not path.is_absolute():
        path = Path(source) / path
    return path.resolve()


def norm_path(value):
    text = str(value)
    if text.startswith("\\\\?\\"):
        text = text[4:]
    return os.path.normcase(os.path.abspath(text))


def png_width(path):
    data = Path(path).read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError(f"{path} is not a valid PNG")
    return struct.unpack(">I", data[16:20])[0]


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prepare_config(source, temp_dir, extra_toml):
    yard_dir = Path(source) / "app/yard"
    base_text = (yard_dir / "product.toml").read_text(encoding="utf-8")
    match = ICON_LINE_RE.search(base_text)
    if not match:
        raise ValueError("app/yard/product.toml has no `icon = \"...\"` entry")
    source_icon = (yard_dir / match.group(1)).resolve()
    if not source_icon.is_file():
        raise FileNotFoundError(f"Missing product icon {source_icon}")
    temp_dir = Path(temp_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)
    icon_copy = temp_dir / "icon.png"
    shutil.copy2(source_icon, icon_copy)
    rewritten = ICON_LINE_RE.sub('icon = "icon.png"', base_text, count=1)
    full_text = rewritten.rstrip("\n") + "\n\n" + extra_toml.lstrip("\n")
    config_path = temp_dir / "product.toml"
    config_path.write_text(full_text, encoding="utf-8")
    return config_path, full_text, icon_copy


def config_forbidden_lines(config_text):
    return [line.strip() for line in config_text.splitlines() if line.strip()]


def parse_lifecycle(text):
    records = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        try:
            records.append(json.loads(raw))
        except json.JSONDecodeError as error:
            raise AssertionError(f"Invalid JSON in lifecycle.jsonl line {lineno}: {error}") from error
    return records


def read_log_delta(log_path, offset):
    log_path = Path(log_path)
    if not log_path.is_file():
        return ""
    size = log_path.stat().st_size
    start = offset if size >= offset else 0
    with log_path.open("rb") as handle:
        handle.seek(start)
        return handle.read().decode("utf-8", errors="replace")


def check_no_text_leaks(streams, forbidden):
    for stream_name, text in streams.items():
        for needle in forbidden:
            if needle and needle in text:
                raise AssertionError(f"Forbidden text leaked into {stream_name}: {needle!r}")


def check_no_binary_leaks(label, data, markers):
    for marker in markers:
        if not marker:
            continue
        for encoding in ("utf-8", "utf-16le"):
            if marker.encode(encoding) in data:
                raise AssertionError(f"Forbidden {encoding} text leaked into {label}: {marker!r}")


def _check_no_errors(records, xtask_log):
    trace_errors = [
        record for record in records
        if record.get("kind") == "line" and record.get("level") == "ERROR"
    ]
    if trace_errors:
        raise AssertionError(f"Unexpected ERROR in xtask lifecycle.jsonl: {trace_errors[:3]}")
    if DIAGNOSTIC_ERROR_RE.search(xtask_log):
        raise AssertionError("Unexpected ERROR line in xtask.log")


def _find_groups(records, name):
    return [
        record for record in records
        if record.get("kind") == "group-start" and record.get("name") == name
    ]


def _lines_for_group(records, group_id):
    return [
        record for record in records
        if record.get("kind") == "line" and record.get("group") == group_id
    ]


def _check_build_config_read_lines_have_no_paths(records, group_id, config, icon_path):
    forbidden_in_lines = [
        str(config),
        config.name,
        str(icon_path),
        icon_path.name,
    ]
    for record in _lines_for_group(records, group_id):
        payload = json.dumps(
            {"message": record.get("message", ""), "fields": record.get("fields", {})},
            ensure_ascii=False,
        )
        for needle in forbidden_in_lines:
            if needle in payload:
                raise AssertionError(
                    f"build-config-read event line leaked path/name {needle!r}: {record}"
                )


def verify_refusal(
    result,
    *,
    system,
    config,
    icon_path,
    config_text,
    out_dir,
    expected_field,
    planted_markers,
):
    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode == 0:
        raise AssertionError("Expected non-zero exit code for refused [permissions.macos] config")

    combined = f"{stdout}\n{stderr}"
    if re.search(r"\bCompiling\s+yard\b", combined):
        raise AssertionError("Bundle started compiling `yard` despite refused config")
    compiling = COMPILING_LINE_RE.findall(combined)
    if compiling:
        raise AssertionError(f"Bundle compiled crate(s) {compiling!r} despite refused config")

    stdout_lines = [line.strip() for line in stdout.splitlines()]
    ran_steps = [line for line in stdout_lines if line in BUNDLE_STEP_LINES]
    if ran_steps:
        raise AssertionError(f"Bundle reached post-config step(s) {ran_steps!r}")

    out_path = Path(out_dir)
    if out_path.exists():
        entries = sorted(p.name for p in out_path.iterdir())
        raise AssertionError(f"Refused bundle created output folder {out_path} with entries {entries!r}")

    expected_token = f"`{expected_field}`"
    if expected_token not in stderr:
        raise AssertionError(f"Expected refusal stderr to name {expected_token}; got: {stderr!r}")

    records = parse_lifecycle(lifecycle)
    if not records:
        raise AssertionError("Expected xtask lifecycle.jsonl records for refusal")
    _check_no_errors(records, xtask_log)

    want_config = norm_path(config)
    config_groups = [
        g for g in _find_groups(records, "build-config-read")
        if norm_path(g.get("fields", {}).get("file", "")) == want_config
    ]
    if len(config_groups) != 1:
        raise AssertionError(
            f"Expected one build-config-read group for {config}, found {len(config_groups)}"
        )
    config_group_id = config_groups[0]["id"]
    expected_info = f"refused: invalid product config field `{expected_field}`"
    config_lines = _lines_for_group(records, config_group_id)
    if not any(
        line.get("level") == "INFO" and line.get("message") == expected_info
        for line in config_lines
    ):
        raise AssertionError(
            f"Expected INFO refusal line {expected_info!r} inside build-config-read; saw {config_lines!r}"
        )
    _check_build_config_read_lines_have_no_paths(records, config_group_id, config, icon_path)

    bundle_group_name = f"bundle-{system}"
    bundle_groups = _find_groups(records, bundle_group_name)
    if len(bundle_groups) != 1:
        raise AssertionError(f"Expected one {bundle_group_name} group, found {len(bundle_groups)}")
    bundle_lines = _lines_for_group(records, bundle_groups[0]["id"])
    if not any(
        line.get("level") == "INFO"
        and line.get("fields", {}).get("step") == "config"
        and line.get("message", "").startswith("refused:")
        and expected_token in line.get("message", "")
        for line in bundle_lines
    ):
        raise AssertionError(
            f"Expected INFO step=config refusal naming {expected_token} in {bundle_group_name}; "
            f"saw {bundle_lines!r}"
        )

    forbidden = [
        *planted_markers,
        *config_forbidden_lines(config_text),
        str(icon_path),
    ]
    check_no_text_leaks(
        {
            "stdout": stdout,
            "stderr": stderr,
            "lifecycle.jsonl": lifecycle,
            "xtask.log": xtask_log,
        },
        forbidden,
    )
    return [
        f"exit={returncode}; no compile; no output created; stderr named {expected_token}; "
        f"INFO refusal verified in build-config-read and {bundle_group_name}; zero leaks."
    ]


def _check_step_order(stdout_lines, expected_steps):
    pos = -1
    for step in expected_steps:
        try:
            idx = stdout_lines.index(step, pos + 1)
        except ValueError as error:
            raise AssertionError(
                f"Expected step {step!r} in bundle stdout; saw {stdout_lines!r}"
            ) from error
        pos = idx


def _extract_printed_digests(stdout_lines):
    pairs = []
    for idx, line in enumerate(stdout_lines):
        if line.startswith("sha256 ") and idx + 1 < len(stdout_lines):
            digest = line.split(" ", 1)[1].strip()
            if re.fullmatch(r"[0-9a-f]{64}", digest):
                pairs.append((digest, stdout_lines[idx + 1]))
    return pairs


def _check_no_forbidden_package_path(rel_path):
    lowered = rel_path.lower()
    for part in FORBIDDEN_PACKAGE_PATH_PARTS:
        if part in lowered:
            raise AssertionError(f"Unexpected macOS permission/bundle path in package: {rel_path!r}")


def verify_ignored(
    result,
    *,
    system,
    arch,
    config,
    icon_path,
    icon_width,
    config_text,
    out_dir,
    planted_markers,
):
    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode != 0:
        raise AssertionError(
            f"Expected `cargo xtask bundle {system}` to succeed (exit {returncode}): {stderr[-500:]}"
        )

    stdout_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    expected_steps = LINUX_STEPS if system == "linux" else WINDOWS_STEPS
    _check_step_order(stdout_lines, expected_steps)

    records = parse_lifecycle(lifecycle)
    if not records:
        raise AssertionError("Expected xtask lifecycle.jsonl records for bundle run")
    _check_no_errors(records, xtask_log)

    want_config = norm_path(config)
    config_groups = [
        g for g in _find_groups(records, "build-config-read")
        if norm_path(g.get("fields", {}).get("file", "")) == want_config
    ]
    if len(config_groups) != 1:
        raise AssertionError(
            f"Expected one build-config-read group for {config}, found {len(config_groups)}"
        )
    config_group_id = config_groups[0]["id"]
    config_lines = _lines_for_group(records, config_group_id)
    perm_lines = [
        line for line in config_lines
        if line.get("level") == "DEBUG" and line.get("message") == "permissions"
    ]
    if len(perm_lines) != 1:
        raise AssertionError(
            f"Expected one DEBUG `permissions` count line in build-config-read; saw {perm_lines!r}"
        )
    fields = perm_lines[0].get("fields", {})
    expected_counts = {"descriptions": 2, "localizations": 1, "resources": 2}
    if {k: fields.get(k) for k in expected_counts} != expected_counts:
        raise AssertionError(
            f"Unexpected build-config-read permissions counts: {fields!r} (expected {expected_counts!r})"
        )
    _check_build_config_read_lines_have_no_paths(records, config_group_id, config, icon_path)

    bundle_group_name = f"bundle-{system}"
    if len(_find_groups(records, bundle_group_name)) != 1:
        raise AssertionError(f"Expected one {bundle_group_name} group in lifecycle.jsonl")

    text_forbidden = [
        *planted_markers,
        *config_forbidden_lines(config_text),
        str(icon_path),
    ]
    check_no_text_leaks(
        {
            "stdout": stdout,
            "stderr": stderr,
            "lifecycle.jsonl": lifecycle,
            "xtask.log": xtask_log,
        },
        text_forbidden,
    )

    package_markers = (*planted_markers, *MACOS_PERMISSION_TOKENS)
    out_path = Path(out_dir)
    if not out_path.is_dir():
        raise AssertionError(f"Expected bundle output directory {out_path}")
    printed = _extract_printed_digests(stdout_lines)
    evidence = [
        f"bundle-{system} succeeded with steps {list(expected_steps)}; "
        f"build-config-read logged {expected_counts}."
    ]

    if system == "linux":
        archive = out_path / f"yard-0.1.0-linux-{arch}.tar.gz"
        app = out_path / "yard.app"
        actual_out = sorted(p.name for p in out_path.iterdir())
        expected_out = sorted([archive.name, app.name])
        if actual_out != expected_out:
            raise AssertionError(f"Unexpected entries in {out_path}: {actual_out!r} != {expected_out!r}")
        if not archive.is_file() or not app.is_dir():
            raise AssertionError(f"Missing expected Linux outputs: {archive}, {app}")
        if not printed or norm_path(printed[-1][1]) != norm_path(archive):
            raise AssertionError(f"Expected sha256 + {archive} in stdout; saw {printed!r}")
        actual_sha = sha256_file(archive)
        if printed[-1][0] != actual_sha:
            raise AssertionError(f"Archive sha256 mismatch: printed {printed[-1][0]} != actual {actual_sha}")

        expected_files = {
            "bin/yard",
            "install.sh",
            "share/applications/vn.risotech.yard.desktop",
            "share/icons/hicolor/512x512/apps/vn.risotech.yard.png",
            *NOTICES,
        }
        if icon_width >= 1024:
            expected_files.add("share/icons/hicolor/1024x1024/apps/vn.risotech.yard.png")

        app_files = {}
        for item in sorted(app.rglob("*")):
            if item.is_dir():
                continue
            rel = item.relative_to(app).as_posix()
            _check_no_forbidden_package_path(rel)
            data = item.read_bytes()
            check_no_binary_leaks(f"yard.app/{rel}", data, package_markers)
            app_files[rel] = data

        if set(app_files) != expected_files:
            raise AssertionError(
                f"Unexpected Linux bundle layout: {sorted(app_files)!r} != {sorted(expected_files)!r}"
            )
        if not app_files["bin/yard"].startswith(b"\x7fELF"):
            raise AssertionError("yard.app/bin/yard is not an ELF binary")
        if os.name != "nt":
            for exe in ("bin/yard", "install.sh"):
                mode = stat.S_IMODE((app / exe).stat().st_mode)
                if not (mode & 0o111):
                    raise AssertionError(f"yard.app/{exe} is not executable (mode {oct(mode)})")
        if not app_files["install.sh"].startswith(b"#!/bin/sh"):
            raise AssertionError("yard.app/install.sh does not start with #!/bin/sh")
        desktop = app_files["share/applications/vn.risotech.yard.desktop"].decode("utf-8")
        for expected_line in (
            "[Desktop Entry]",
            "Name=yard",
            "Icon=vn.risotech.yard",
            "MimeType=x-scheme-handler/yard;",
        ):
            if expected_line not in desktop.splitlines():
                raise AssertionError(f"Missing {expected_line!r} in .desktop entry")

        tar_files = {}
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                rel = member.name.lstrip("./")
                _check_no_forbidden_package_path(rel)
                extracted = tar.extractfile(member)
                assert extracted is not None
                tar_files[rel] = extracted.read()
        expected_tar = {f"yard.app/{rel}" for rel in expected_files}
        if set(tar_files) != expected_tar:
            raise AssertionError(
                f"Unexpected tarball entries: {sorted(tar_files)!r} != {sorted(expected_tar)!r}"
            )
        for rel, data in app_files.items():
            if tar_files[f"yard.app/{rel}"] != data:
                raise AssertionError(f"Tarball entry yard.app/{rel} differs from unpacked file")
        evidence.append(
            f"Verified {archive.name} (sha256={actual_sha[:12]}...) and {len(app_files)} files in "
            "yard.app and tarball; zero macOS permission files or planted text."
        )
    else:
        installer = out_path / f"yard-0.1.0-{arch}-setup.exe"
        zip_path = out_path / f"yard-0.1.0-windows-{arch}.zip"
        actual_out = sorted(p.name for p in out_path.iterdir())
        symbols = out_path / f"yard-0.1.0-windows-{arch}-symbols"
        expected_out = sorted([installer.name, zip_path.name, symbols.name])
        pdb = symbols / "yard.pdb"
        if not symbols.is_dir() or [p.name for p in symbols.iterdir()] != [pdb.name] or not pdb.is_file():
            raise AssertionError("Expected only yard.pdb in the Windows symbols folder")
        if actual_out != expected_out:
            raise AssertionError(f"Unexpected entries in {out_path}: {actual_out!r} != {expected_out!r}")
        if not installer.is_file() or not zip_path.is_file():
            raise AssertionError(f"Missing expected Windows outputs: {installer}, {zip_path}")

        printed_map = {norm_path(path): digest for digest, path in printed}
        for artifact in (installer, zip_path):
            key = norm_path(artifact)
            if key not in printed_map:
                raise AssertionError(f"Expected sha256 + {artifact} in stdout; saw {printed!r}")
            actual_sha = sha256_file(artifact)
            if printed_map[key] != actual_sha:
                raise AssertionError(
                    f"SHA-256 mismatch for {artifact.name}: printed {printed_map[key]} != actual {actual_sha}"
                )

        installer_bytes = installer.read_bytes()
        if not installer_bytes.startswith(b"MZ"):
            raise AssertionError(f"{installer.name} does not start with MZ header")
        check_no_binary_leaks(installer.name, installer_bytes, package_markers)

        expected_zip_files = {"yard/yard.exe", *(f"yard/{name}" for name in NOTICES)}
        zip_files = {}
        with zipfile.ZipFile(zip_path, "r") as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                rel = info.filename.replace("\\", "/").lstrip("./")
                _check_no_forbidden_package_path(rel)
                data = archive.read(info)
                check_no_binary_leaks(f"{zip_path.name}:{rel}", data, package_markers)
                zip_files[rel] = data
        if set(zip_files) != expected_zip_files:
            raise AssertionError(
                f"Unexpected Windows zip entries: {sorted(zip_files)!r} != {sorted(expected_zip_files)!r}"
            )
        if not zip_files["yard/yard.exe"].startswith(b"MZ"):
            raise AssertionError("yard/yard.exe inside zip does not start with MZ header")
        evidence.append(
            f"Verified {installer.name}, {zip_path.name} (matching SHA-256 digests), "
            f"and {len(zip_files)} zip entries; zero macOS permission files or planted text."
        )

    return evidence


def build_xtask(source, results):
    env = {**os.environ, "CARGO_TERM_COLOR": "never"}
    proc = subprocess.run(
        ["cargo", "build", "--locked", "--package", "xtask"],
        cwd=source,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    (results / "build-xtask.log").write_text(proc.stdout, encoding="utf-8")
    return proc.returncode, proc.stdout


def run_xtask_bundle(source, system, config, out_dir, target_dir):
    xtask_log_path = target_dir / "xtask.log"
    lifecycle_path = target_dir / "lifecycle.jsonl"
    offset = xtask_log_path.stat().st_size if xtask_log_path.is_file() else 0
    if lifecycle_path.is_file():
        lifecycle_path.unlink()
    env = {
        **os.environ,
        "CARGO_TERM_COLOR": "never",
        "XTASK_LIFECYCLE": XTASK_LIFECYCLE,
    }
    proc = subprocess.run(
        [
            "cargo",
            "xtask",
            "bundle",
            system,
            "--package",
            "yard",
            "--config",
            str(config),
            "--out",
            str(out_dir),
        ],
        cwd=source,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    lifecycle_text = (
        lifecycle_path.read_text(encoding="utf-8", errors="replace")
        if lifecycle_path.is_file()
        else ""
    )
    xtask_log_delta = read_log_delta(xtask_log_path, offset)
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "lifecycle": lifecycle_text,
        "xtask_log": xtask_log_delta,
    }


def write_case(results, name, status, detail, checks_lines, *, stdout="", stderr="", lifecycle="", xtask_log=""):
    directory = Path(results) / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "result.txt").write_text(f"{status}\n{detail}\n", encoding="utf-8")
    (directory / "checks.txt").write_text("\n".join(checks_lines) + "\n", encoding="utf-8")
    (directory / "stdout.log").write_text(stdout, encoding="utf-8")
    (directory / "stderr.log").write_text(stderr, encoding="utf-8")
    (directory / "lifecycle.jsonl").write_text(lifecycle, encoding="utf-8")
    (directory / "xtask.log").write_text(xtask_log, encoding="utf-8")
    print(f"{name}: {status} - {detail}", flush=True)


def run_refused_case(source, results, system, target_dir):
    stdout_parts, stderr_parts, lifecycle_parts, xtask_log_parts, checks_lines = [], [], [], [], []
    try:
        for fixture in REFUSAL_FIXTURES:
            with tempfile.TemporaryDirectory(prefix=f"yard-perm-refused-{fixture.label}-") as tmp:
                tmp_path = Path(tmp)
                config, config_text, icon_copy = prepare_config(source, tmp_path / "cfg", fixture.extra_toml)
                out_dir = tmp_path / "out"
                run = run_xtask_bundle(source, system, config, out_dir, target_dir)
                stdout_parts.append(f"=== {fixture.label} ===\n{run['stdout']}")
                stderr_parts.append(f"=== {fixture.label} ===\n{run['stderr']}")
                if run["lifecycle"]:
                    lifecycle_parts.append(run["lifecycle"].rstrip("\n"))
                if run["xtask_log"]:
                    xtask_log_parts.append(run["xtask_log"].rstrip("\n"))
                summary = verify_refusal(
                    run,
                    system=system,
                    config=config,
                    icon_path=icon_copy,
                    config_text=config_text,
                    out_dir=out_dir,
                    expected_field=fixture.expected_field,
                    planted_markers=fixture.planted_markers,
                )
                checks_lines.extend(f"[{fixture.label}] {line}" for line in summary)
        detail = (
            f"Refused {len(REFUSAL_FIXTURES)} bad [permissions.macos] fixtures before compiling "
            f"`yard` on {system}, naming each failing field with INFO-only logging and zero leaks."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "permissions-refused",
        status,
        detail,
        checks_lines,
        stdout="\n".join(stdout_parts),
        stderr="\n".join(stderr_parts),
        lifecycle="\n".join(lifecycle_parts) + ("\n" if lifecycle_parts else ""),
        xtask_log="\n".join(xtask_log_parts) + ("\n" if xtask_log_parts else ""),
    )


def run_ignored_case(source, results, system, arch, target_dir):
    checks_lines = []
    run = {"stdout": "", "stderr": "", "lifecycle": "", "xtask_log": ""}
    try:
        with tempfile.TemporaryDirectory(prefix="yard-perm-ignored-") as tmp:
            tmp_path = Path(tmp)
            config, config_text, icon_copy = prepare_config(source, tmp_path / "cfg", VALID_SECTION)
            icon_width = png_width(icon_copy)
            out_dir = tmp_path / "out"
            run = run_xtask_bundle(source, system, config, out_dir, target_dir)
            checks_lines = verify_ignored(
                run,
                system=system,
                arch=arch,
                config=config,
                icon_path=icon_copy,
                icon_width=icon_width,
                config_text=config_text,
                out_dir=out_dir,
                planted_markers=VALID_MARKERS,
            )
        detail = (
            f"`cargo xtask bundle {system}` succeeded with valid [permissions.macos] (en/vi, "
            "camera/audio_input), matching expected layout and SHA-256 with zero planted text "
            "or macOS permission files in the package or logs."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "permissions-ignored",
        status,
        detail,
        checks_lines,
        stdout=run["stdout"],
        stderr=run["stderr"],
        lifecycle=run["lifecycle"],
        xtask_log=run["xtask_log"],
    )


def main(source, results):
    source = Path(source).resolve()
    results = Path(results).resolve()
    results.mkdir(parents=True, exist_ok=True)
    system = host_system()
    arch = host_arch()
    target_dir = target_dir_for(source)

    build_code, _ = build_xtask(source, results)
    if build_code != 0:
        detail = f"Building xtask failed with exit {build_code}. See build-xtask.log."
        for case in ("permissions-refused", "permissions-ignored"):
            write_case(results, case, "FAIL", detail, [detail])
        return

    run_refused_case(source, results, system, target_dir)
    run_ignored_case(source, results, system, arch, target_dir)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
