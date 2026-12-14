"""Verify linux-flatpak part A (desktop metadata and AppStream metainfo) on Linux."""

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
import tomllib
import xml.etree.ElementTree as ET


LINUX_CASES = (
    "linux-metadata-bundle",
    "linux-metadata-refused",
    "linux-metadata-absent",
)
XTASK_LIFECYCLE = "info,xtask=debug,yard_build_config=debug"
LINUX_STEPS = ("stages", "build", "icon", "bundle", "archive")
BUNDLE_STEP_LINES = frozenset(LINUX_STEPS)
NOTICES = ("VSCode-NOTICE", "Fonts-NOTICE", "Lilex-OFL.txt", "Lucide-NOTICE")
XML_LANG_ATTR = "{http://www.w3.org/XML/1998/namespace}lang"

DIAGNOSTIC_ERROR_RE = re.compile(r"^\S+\s+ERROR\s+\[", re.MULTILINE)
COMPILING_LINE_RE = re.compile(r"^\s*Compiling\s+(\S+)", re.MULTILINE)
ICON_LINE_RE = re.compile(r'^icon\s*=\s*"([^"]+)"\s*$', re.MULTILINE)

PLANTED_ICON_NAME = "planted_linux_icon_7341.png"
PLANTED_COMMENT_TOKEN = "planted_linux_comment_6419"
PLANTED_COMMENT = f" Fast\\clean\tnotes; {PLANTED_COMMENT_TOKEN} "
EXPECTED_ESCAPED_COMMENT = f"\\sFast\\\\clean\\tnotes; {PLANTED_COMMENT_TOKEN}\\s"
FULL_CATEGORIES = ("Utility", "Office")
EXPECTED_CATEGORIES_VALUE = "Utility;Office;"

PLANTED_META_DIR = "planted_meta_8821"
PLANTED_META_FILE = "planted_template_8821.metainfo.xml"
PLANTED_META_REL = f"{PLANTED_META_DIR}/{PLANTED_META_FILE}"
PLANTED_META_SUMMARY_TOKEN = "planted_meta_summary_4291"
PLANTED_META_SUMMARY = f"Fast workspace for structured notes {PLANTED_META_SUMMARY_TOKEN}"
PLANTED_META_DESC = "Organize technical notes, links, and diagrams in one fast desktop workspace."
PLANTED_META_LICENSE = "CC0-1.0"
PLANTED_PROJECT_LICENSE = "MIT"
PLANTED_META_URL = "https://yardtest.org/yard"
PLANTED_META_DEV_ID = "vn.risotech"
PLANTED_META_DEV_NAME = "Yard Test"
PLANTED_META_CAPTION = "Main workspace view"
PLANTED_META_IMAGE = "https://yardtest.org/yard/main.png"
PLANTED_RELEASE_DATE = "2025-01-15"
PLANTED_RELEASE_DESC = "Initial release."
PLACEHOLDER_APP_NAME = "Placeholder Template Name"
PLACEHOLDER_LAUNCHABLE = "placeholder.desktop"


def render_metainfo_template(identifier):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<component type="desktop-application">\n'
        f"  <id>{identifier}</id>\n"
        f"  <metadata_license>{PLANTED_META_LICENSE}</metadata_license>\n"
        f"  <project_license>{PLANTED_PROJECT_LICENSE}</project_license>\n"
        f"  <name>{PLACEHOLDER_APP_NAME}</name>\n"
        f"  <summary>{PLANTED_META_SUMMARY}</summary>\n"
        "  <description>\n"
        f"    <p>{PLANTED_META_DESC}</p>\n"
        "  </description>\n"
        f'  <launchable type="desktop-id">{PLACEHOLDER_LAUNCHABLE}</launchable>\n'
        f'  <url type="homepage">{PLANTED_META_URL}</url>\n'
        f'  <developer id="{PLANTED_META_DEV_ID}">\n'
        f"    <name>{PLANTED_META_DEV_NAME}</name>\n"
        "  </developer>\n"
        "  <screenshots>\n"
        '    <screenshot type="default">\n'
        f"      <caption>{PLANTED_META_CAPTION}</caption>\n"
        f'      <image type="source" width="1280" height="720">{PLANTED_META_IMAGE}</image>\n'
        "    </screenshot>\n"
        "  </screenshots>\n"
        '  <content_rating type="oars-1.1"/>\n'
        "  <releases>\n"
        f'    <release version="0.0.1" date="{PLANTED_RELEASE_DATE}">\n'
        "      <description>\n"
        f"        <p>{PLANTED_RELEASE_DESC}</p>\n"
        "      </description>\n"
        "    </release>\n"
        "  </releases>\n"
        "</component>\n"
    )


def toml_basic_string(value):
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


@dataclass(frozen=True)
class RefusalFixture:
    label: str
    expected_field: str
    expect_config_refusal: bool
    extra_toml: str
    planted_markers: tuple[str, ...]
    metainfo_rel: str | None = None
    metainfo_xml: str | None = None
    extra_path_markers: tuple[str, ...] = ()


MISMATCH_META_DIR = "planted_meta_5104"
MISMATCH_META_FILE = "planted_mismatch_5104.metainfo.xml"
MISMATCH_META_REL = f"{MISMATCH_META_DIR}/{MISMATCH_META_FILE}"
MISSING_META_DIR = "planted_meta_5105"
MISSING_META_FILE = "missing_template_5105.metainfo.xml"
MISSING_META_REL = f"{MISSING_META_DIR}/{MISSING_META_FILE}"

REFUSAL_FIXTURES = (
    RefusalFixture(
        label="audio-without-audiovideo",
        expected_field="release.linux.categories",
        expect_config_refusal=True,
        extra_toml=(
            "[release.linux]\n"
            'comment = "Planted refused audio comment 5101"\n'
            'categories = ["Audio"]\n'
        ),
        planted_markers=("Planted refused audio comment 5101", "5101"),
    ),
    RefusalFixture(
        label="unregistered-category",
        expected_field="release.linux.categories",
        expect_config_refusal=True,
        extra_toml=(
            "[release.linux]\n"
            'comment = "Planted refused unregistered comment 5102"\n'
            'categories = ["Utility", "NotACategory"]\n'
        ),
        planted_markers=("Planted refused unregistered comment 5102", "5102"),
    ),
    RefusalFixture(
        label="no-main-category",
        expected_field="release.linux.categories",
        expect_config_refusal=True,
        extra_toml=(
            "[release.linux]\n"
            'comment = "Planted refused nomain comment 5103"\n'
            'categories = ["TextEditor"]\n'
        ),
        planted_markers=("Planted refused nomain comment 5103", "5103"),
    ),
    RefusalFixture(
        label="mismatched-metainfo-id",
        expected_field="release.linux.metainfo",
        expect_config_refusal=False,
        extra_toml=(
            "[release.linux]\n"
            'comment = "Planted refused mismatch comment 5104"\n'
            'categories = ["Utility"]\n'
            f'metainfo = "{MISMATCH_META_REL}"\n'
        ),
        planted_markers=(
            "Planted refused mismatch comment 5104",
            "org.other.wrong_id_5104",
            "wrong_id_5104",
            "Planted mismatch summary 5104",
            "<component",
            "<summary",
        ),
        metainfo_rel=MISMATCH_META_REL,
        metainfo_xml=(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<component type="desktop-application">\n'
            "  <id>org.other.wrong_id_5104</id>\n"
            "  <metadata_license>CC0-1.0</metadata_license>\n"
            "  <project_license>MIT</project_license>\n"
            "  <summary>Planted mismatch summary 5104</summary>\n"
            "  <description><p>Mismatch template body.</p></description>\n"
            '  <content_rating type="oars-1.1"/>\n'
            "</component>\n"
        ),
        extra_path_markers=(MISMATCH_META_DIR, MISMATCH_META_FILE),
    ),
    RefusalFixture(
        label="missing-metainfo-path",
        expected_field="release.linux.metainfo",
        expect_config_refusal=True,
        extra_toml=(
            "[release.linux]\n"
            'comment = "Planted refused missing comment 5105"\n'
            f'metainfo = "{MISSING_META_REL}"\n'
        ),
        planted_markers=("Planted refused missing comment 5105",),
        extra_path_markers=(MISSING_META_DIR, MISSING_META_FILE),
    ),
)


def is_linux_host():
    return os.name != "nt" and sys.platform.startswith("linux")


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


def read_product_toml(path):
    return tomllib.loads(Path(path).read_text(encoding="utf-8"))


def prepare_config(
    source,
    temp_dir,
    extra_toml,
    *,
    icon_name=PLANTED_ICON_NAME,
    metainfo_rel=None,
    metainfo_xml=None,
):
    yard_dir = Path(source) / "app/yard"
    base_path = yard_dir / "product.toml"
    base_text = base_path.read_text(encoding="utf-8")
    match = ICON_LINE_RE.search(base_text)
    if not match:
        raise ValueError('app/yard/product.toml has no `icon = "..."` entry')
    source_icon = (yard_dir / match.group(1)).resolve()
    if not source_icon.is_file():
        raise FileNotFoundError(f"Missing product icon {source_icon}")
    temp_dir = Path(temp_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)
    icon_copy = temp_dir / icon_name
    shutil.copy2(source_icon, icon_copy)
    rewritten = ICON_LINE_RE.sub(f'icon = "{icon_name}"', base_text, count=1)
    full_text = rewritten.rstrip("\n") + "\n\n" + extra_toml.lstrip("\n")
    config_path = (temp_dir / "product.toml").resolve()
    config_path.write_text(full_text, encoding="utf-8")
    metainfo_path = None
    if metainfo_rel is not None and metainfo_xml is not None:
        metainfo_path = temp_dir / metainfo_rel
        metainfo_path.parent.mkdir(parents=True, exist_ok=True)
        metainfo_path.write_text(metainfo_xml, encoding="utf-8")
    return config_path, full_text, icon_copy.resolve(), metainfo_path


def parse_desktop_entry(text):
    if not text.endswith("\n"):
        raise AssertionError(f"Desktop entry must end with a newline:\n{text}")
    lines = text.splitlines()
    if not lines or lines[0] != "[Desktop Entry]":
        raise AssertionError(f"Desktop entry must start with [Desktop Entry]:\n{text}")
    fields = {}
    for line in lines[1:]:
        if not line:
            raise AssertionError(f"Unexpected blank line in desktop entry:\n{text}")
        if "=" not in line:
            raise AssertionError(f"Expected Key=Value line in desktop entry, got {line!r}")
        key, value = line.split("=", 1)
        if key in fields:
            raise AssertionError(f"Duplicate desktop entry key {key!r}")
        fields[key] = value
    return fields


def _direct_children(element, tag):
    return [child for child in element if child.tag == tag]


def verify_metainfo_xml(
    xml_text,
    *,
    expected_id,
    expected_name,
    expected_version,
    expected_summary=PLANTED_META_SUMMARY,
    expected_desc=PLANTED_META_DESC,
    expected_metadata_license=PLANTED_META_LICENSE,
    expected_project_license=PLANTED_PROJECT_LICENSE,
    expected_url=PLANTED_META_URL,
    expected_dev_id=PLANTED_META_DEV_ID,
    expected_dev_name=PLANTED_META_DEV_NAME,
    expected_caption=PLANTED_META_CAPTION,
    expected_image=PLANTED_META_IMAGE,
    expected_date=PLANTED_RELEASE_DATE,
    expected_release_desc=PLANTED_RELEASE_DESC,
):
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as error:
        raise AssertionError(f"Metainfo XML is not well-formed: {error}\n{xml_text}") from error

    if root.tag != "component" or root.attrib.get("type") != "desktop-application":
        raise AssertionError(
            f"Expected <component type=\"desktop-application\"> root, got <{root.tag} {root.attrib}>"
        )

    ids = _direct_children(root, "id")
    if len(ids) != 1 or (ids[0].text or "") != expected_id:
        raise AssertionError(f"Expected single <id>{expected_id}</id>, got {[(e.text, e.attrib) for e in ids]}")

    names = [child for child in _direct_children(root, "name") if XML_LANG_ATTR not in child.attrib]
    if len(names) != 1 or (names[0].text or "") != expected_name:
        raise AssertionError(
            f"Expected single unlocalized <name>{expected_name}</name>, "
            f"got {[(e.text, e.attrib) for e in names]}"
        )
    if PLACEHOLDER_APP_NAME in xml_text:
        raise AssertionError("Placeholder template name remained in rendered metainfo XML")

    launchables = [
        child for child in _direct_children(root, "launchable")
        if child.attrib.get("type") == "desktop-id"
    ]
    expected_launchable = f"{expected_id}.desktop"
    if len(launchables) != 1 or (launchables[0].text or "") != expected_launchable:
        raise AssertionError(
            f"Expected single <launchable type=\"desktop-id\">{expected_launchable}</launchable>, "
            f"got {[(e.text, e.attrib) for e in launchables]}"
        )
    if PLACEHOLDER_LAUNCHABLE in xml_text:
        raise AssertionError("Placeholder launchable remained in rendered metainfo XML")

    releases_nodes = _direct_children(root, "releases")
    if len(releases_nodes) != 1:
        raise AssertionError(f"Expected one <releases> element, got {len(releases_nodes)}")
    releases = _direct_children(releases_nodes[0], "release")
    if not releases:
        raise AssertionError("Expected at least one <release> element")
    first_release = releases[0]
    if first_release.attrib.get("version") != expected_version:
        raise AssertionError(
            f"Expected release version={expected_version!r}, got {first_release.attrib!r}"
        )
    if expected_date is not None and first_release.attrib.get("date") != expected_date:
        raise AssertionError(
            f"Expected release date={expected_date!r} preserved, got {first_release.attrib!r}"
        )
    if expected_release_desc is not None:
        rel_desc = _direct_children(first_release, "description")
        rel_p = _direct_children(rel_desc[0], "p") if rel_desc else []
        if not rel_p or (rel_p[0].text or "") != expected_release_desc:
            raise AssertionError("Release <description><p> from template was not preserved")

    for tag, want in (
        ("metadata_license", expected_metadata_license),
        ("project_license", expected_project_license),
        ("summary", expected_summary),
    ):
        found = _direct_children(root, tag)
        if len(found) != 1 or (found[0].text or "") != want:
            raise AssertionError(f"Expected <{tag}>{want}</{tag}>, got {[e.text for e in found]}")

    descs = _direct_children(root, "description")
    desc_ps = _direct_children(descs[0], "p") if len(descs) == 1 else []
    if len(desc_ps) != 1 or (desc_ps[0].text or "") != expected_desc:
        raise AssertionError("Template <description><p> was not preserved")

    urls = [c for c in _direct_children(root, "url") if c.attrib.get("type") == "homepage"]
    if len(urls) != 1 or (urls[0].text or "") != expected_url:
        raise AssertionError(f"Template homepage <url> was not preserved: {[u.text for u in urls]}")

    devs = _direct_children(root, "developer")
    dev_names = _direct_children(devs[0], "name") if len(devs) == 1 else []
    if (
        len(devs) != 1
        or devs[0].attrib.get("id") != expected_dev_id
        or len(dev_names) != 1
        or (dev_names[0].text or "") != expected_dev_name
    ):
        raise AssertionError("Template <developer><name> was not preserved untouched")

    screenshots = _direct_children(root, "screenshots")
    shots = _direct_children(screenshots[0], "screenshot") if len(screenshots) == 1 else []
    captions = _direct_children(shots[0], "caption") if len(shots) == 1 else []
    images = _direct_children(shots[0], "image") if len(shots) == 1 else []
    if (
        len(shots) != 1
        or shots[0].attrib.get("type") != "default"
        or len(captions) != 1
        or (captions[0].text or "") != expected_caption
        or len(images) != 1
        or (images[0].text or "") != expected_image
        or images[0].attrib.get("width") != "1280"
        or images[0].attrib.get("height") != "720"
    ):
        raise AssertionError("Template <screenshots> block was not preserved")

    ratings = _direct_children(root, "content_rating")
    if len(ratings) != 1 or ratings[0].attrib.get("type") != "oars-1.1":
        raise AssertionError("Template <content_rating type=\"oars-1.1\"/> was not preserved")


def run_validator(tool, args):
    binary = shutil.which(tool)
    if not binary:
        raise AssertionError(f"Required validator `{tool}` is not installed on PATH")
    proc = subprocess.run(
        [binary, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout, proc.stderr


def verify_desktop_file_validate(desktop_path, *, runner=run_validator):
    code, stdout, stderr = runner("desktop-file-validate", [str(desktop_path)])
    if code != 0:
        raise AssertionError(
            f"desktop-file-validate failed (exit {code}) for {desktop_path}:\n"
            f"stdout: {stdout}\nstderr: {stderr}"
        )
    return f"desktop-file-validate exited 0 ({desktop_path.name})."


def verify_appstreamcli_validate(metainfo_path, *, runner=run_validator):
    code, stdout, stderr = runner("appstreamcli", ["validate", "--no-net", str(metainfo_path)])
    if code != 0:
        raise AssertionError(
            f"appstreamcli validate --no-net failed (exit {code}) for {metainfo_path}:\n"
            f"stdout: {stdout}\nstderr: {stderr}"
        )
    summary = " ".join(line.strip() for line in stdout.splitlines() if line.strip())
    return f"appstreamcli validate --no-net exited 0 ({metainfo_path.name}): {summary or 'OK'}"


def unpack_tarball(archive_path, dest_dir):
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    files = {}
    modes = {}
    with tarfile.open(archive_path, "r:gz") as tar:
        for member in tar.getmembers():
            rel = member.name.lstrip("./")
            if not rel:
                continue
            target = (dest / rel).resolve()
            if dest not in target.parents and target != dest:
                raise AssertionError(f"Tarball member escapes destination: {member.name!r}")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                raise AssertionError(f"Unexpected non-regular member in tarball: {member.name!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            extracted = tar.extractfile(member)
            assert extracted is not None
            data = extracted.read()
            target.write_bytes(data)
            if os.name != "nt":
                os.chmod(target, member.mode & 0o777)
            files[rel] = data
            modes[rel] = member.mode & 0o777
    return files, modes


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


def _check_no_errors(records, xtask_log, *, forbid_warn=False):
    bad_levels = ("ERROR", "WARN") if forbid_warn else ("ERROR",)
    trace_bad = [
        record for record in records
        if record.get("kind") == "line" and record.get("level") in bad_levels
    ]
    if trace_bad:
        raise AssertionError(f"Unexpected {'/'.join(bad_levels)} in xtask lifecycle.jsonl: {trace_bad[:3]}")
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


def _scrub_allowed_paths(text, allowed_paths):
    scrubbed = text
    for path in sorted(allowed_paths, key=len, reverse=True):
        if path:
            scrubbed = scrubbed.replace(path, "")
    return scrubbed


def check_trace_no_extra_paths(
    records,
    *,
    allowed_config_paths,
    disallowed_markers,
    strict_extensions=True,
):
    allowed = tuple(dict.fromkeys(str(p) for p in allowed_config_paths if p))
    forbidden_substrings = ("/", "\\", ".toml", ".png", ".tar.gz", ".bundle-", "yard-binary")
    if strict_extensions:
        forbidden_substrings = (*forbidden_substrings, ".xml", ".app")

    for record in records:
        kind = record.get("kind")
        if kind == "line" and record.get("group") is None:
            raise AssertionError(f"Lifecycle line outside any group: {record!r}")
        if kind not in ("group-start", "line"):
            continue
        pairs = []
        if kind == "group-start":
            pairs.append(("name", str(record.get("name", ""))))
        else:
            pairs.append(("message", str(record.get("message", ""))))
        for key, value in (record.get("fields") or {}).items():
            pairs.append((str(key), str(value)))

        for key, text in pairs:
            if key == "log.file":
                continue
            scrubbed = _scrub_allowed_paths(text, allowed)
            for token in forbidden_substrings:
                if token in scrubbed:
                    raise AssertionError(
                        f"Lifecycle {kind} leaked disallowed path token {token!r} in "
                        f"{key}={text!r} (allowed only {allowed!r}): {record!r}"
                    )
            for marker in disallowed_markers:
                if marker and (marker in key or marker in scrubbed):
                    raise AssertionError(
                        f"Lifecycle {kind} leaked disallowed marker {marker!r} in "
                        f"{key}={text!r}: {record!r}"
                    )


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


def verify_bundle_run(
    result,
    *,
    arch,
    product,
    config,
    out_dir,
    unpack_dir,
    icon_width,
    expect_metadata,
    allowed_config_paths,
    disallowed_markers,
    planted_content_markers,
    validator_runner=run_validator,
):
    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode != 0:
        raise AssertionError(
            f"Expected `cargo xtask bundle linux` to succeed (exit {returncode}): {stderr[-500:]}"
        )

    stdout_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    _check_step_order(stdout_lines, LINUX_STEPS)

    records = parse_lifecycle(lifecycle)
    if not records:
        raise AssertionError("Expected xtask lifecycle.jsonl records for bundle run")
    _check_no_errors(records, xtask_log, forbid_warn=True)

    bundle_groups = _find_groups(records, "bundle-linux")
    if len(bundle_groups) != 1:
        raise AssertionError(f"Expected one bundle-linux group, found {len(bundle_groups)}")
    bundle_group_id = bundle_groups[0]["id"]
    bundle_lines = _lines_for_group(records, bundle_group_id)

    expected_categories = len(FULL_CATEGORIES) if expect_metadata else 0
    expected_comment = bool(expect_metadata)
    expected_metainfo = bool(expect_metadata)

    meta_lines = [
        line for line in bundle_lines
        if line.get("level") == "DEBUG" and line.get("message") == "metadata"
    ]
    if len(meta_lines) != 1:
        raise AssertionError(
            f"Expected one DEBUG `metadata` event inside bundle-linux; saw {meta_lines!r}"
        )
    meta_fields = meta_lines[0].get("fields") or {}
    want_meta = {
        "categories": expected_categories,
        "comment": expected_comment,
        "metainfo": expected_metainfo,
    }
    if {k: meta_fields.get(k) for k in want_meta} != want_meta:
        raise AssertionError(
            f"Unexpected bundle-linux metadata fields: {meta_fields!r} (expected {want_meta!r})"
        )

    want_config = norm_path(config)
    config_groups = [
        g for g in _find_groups(records, "build-config-read")
        if norm_path(g.get("fields", {}).get("file", "")) == want_config
    ]
    if len(config_groups) != 1:
        raise AssertionError(
            f"Expected one build-config-read group for {config}, found {len(config_groups)}"
        )
    config_lines = _lines_for_group(records, config_groups[0]["id"])
    cfg_meta_lines = [
        line for line in config_lines
        if line.get("level") == "DEBUG" and line.get("message") == "linux metadata"
    ]
    if expect_metadata:
        if len(cfg_meta_lines) != 1:
            raise AssertionError(
                f"Expected one DEBUG `linux metadata` line in build-config-read; saw {cfg_meta_lines!r}"
            )
        cfg_fields = cfg_meta_lines[0].get("fields") or {}
        if {k: cfg_fields.get(k) for k in want_meta} != want_meta:
            raise AssertionError(
                f"Unexpected build-config-read linux metadata fields: {cfg_fields!r}"
            )
    else:
        if cfg_meta_lines:
            raise AssertionError(
                f"Expected no `linux metadata` line when [release.linux] is absent; saw {cfg_meta_lines!r}"
            )

    check_trace_no_extra_paths(
        records,
        allowed_config_paths=allowed_config_paths,
        disallowed_markers=(*disallowed_markers, *planted_content_markers),
        strict_extensions=True,
    )
    check_no_text_leaks(
        {
            "lifecycle.jsonl": lifecycle,
            "xtask.log": xtask_log,
            "stdout": stdout,
            "stderr": stderr,
        },
        planted_content_markers,
    )
    check_no_text_leaks({"xtask.log": xtask_log}, disallowed_markers)

    name = product["name"]
    version = product["version"]
    identifier = product["identifier"]
    url_scheme = product["url_scheme"]

    out_path = Path(out_dir)
    if not out_path.is_dir():
        raise AssertionError(f"Expected bundle output directory {out_path}")
    archive = out_path / f"{name}-{version}-linux-{arch}.tar.gz"
    app = out_path / f"{name}.app"
    actual_out = sorted(p.name for p in out_path.iterdir())
    expected_out = sorted([archive.name, app.name])
    if actual_out != expected_out:
        raise AssertionError(f"Unexpected entries in {out_path}: {actual_out!r} != {expected_out!r}")
    if not archive.is_file() or not app.is_dir():
        raise AssertionError(f"Missing expected Linux outputs: {archive}, {app}")

    printed = _extract_printed_digests(stdout_lines)
    if not printed or norm_path(printed[-1][1]) != norm_path(archive):
        raise AssertionError(f"Expected sha256 + {archive} in stdout; saw {printed!r}")
    actual_sha = sha256_file(archive)
    if printed[-1][0] != actual_sha:
        raise AssertionError(f"Archive sha256 mismatch: printed {printed[-1][0]} != actual {actual_sha}")

    desktop_rel = f"share/applications/{identifier}.desktop"
    metainfo_rel = f"share/metainfo/{identifier}.metainfo.xml"
    expected_files = {
        f"bin/{name}",
        "install.sh",
        desktop_rel,
        f"share/icons/hicolor/512x512/apps/{identifier}.png",
        *NOTICES,
    }
    if icon_width >= 1024:
        expected_files.add(f"share/icons/hicolor/1024x1024/apps/{identifier}.png")
    if expect_metadata:
        expected_files.add(metainfo_rel)

    app_files = {}
    for item in sorted(app.rglob("*")):
        if item.is_dir():
            continue
        rel = item.relative_to(app).as_posix()
        app_files[rel] = item.read_bytes()
    if set(app_files) != expected_files:
        raise AssertionError(
            f"Unexpected {name}.app layout: {sorted(app_files)!r} != {sorted(expected_files)!r}"
        )
    if not app_files[f"bin/{name}"].startswith(b"\x7fELF"):
        raise AssertionError(f"{name}.app/bin/{name} is not an ELF binary")
    if os.name != "nt":
        for exe in (f"bin/{name}", "install.sh"):
            mode = stat.S_IMODE((app / exe).stat().st_mode)
            if not (mode & 0o111):
                raise AssertionError(f"{name}.app/{exe} is not executable (mode {oct(mode)})")
        if expect_metadata:
            meta_mode = stat.S_IMODE((app / metainfo_rel).stat().st_mode)
            if meta_mode != 0o644:
                raise AssertionError(f"{metainfo_rel} mode expected 0o644, got {oct(meta_mode)}")

    tar_files, tar_modes = unpack_tarball(archive, unpack_dir)
    expected_tar = {f"{name}.app/{rel}" for rel in expected_files}
    if set(tar_files) != expected_tar:
        raise AssertionError(
            f"Unexpected tarball entries: {sorted(tar_files)!r} != {sorted(expected_tar)!r}"
        )
    for rel, data in app_files.items():
        if tar_files[f"{name}.app/{rel}"] != data:
            raise AssertionError(f"Tarball entry {name}.app/{rel} differs from unpacked {name}.app file")

    unpack_app = Path(unpack_dir) / f"{name}.app"
    desktop_path = unpack_app / desktop_rel
    desktop_bytes = desktop_path.read_bytes()
    desktop_fields = parse_desktop_entry(desktop_bytes.decode("utf-8"))

    expected_desktop = {
        "Version": "1.0",
        "Type": "Application",
        "Name": name,
        "Exec": f"{name} %U",
        "TryExec": name,
        "Icon": identifier,
        "StartupNotify": "true",
        "StartupWMClass": identifier,
        "MimeType": f"x-scheme-handler/{url_scheme};",
    }
    if expect_metadata:
        expected_desktop["Comment"] = EXPECTED_ESCAPED_COMMENT
        expected_desktop["Categories"] = EXPECTED_CATEGORIES_VALUE

    if desktop_fields != expected_desktop:
        raise AssertionError(
            f"Desktop entry fields mismatch:\nactual:   {desktop_fields!r}\nexpected: {expected_desktop!r}"
        )

    install_bytes = (unpack_app / "install.sh").read_bytes()
    install_text = install_bytes.decode("utf-8")
    if f"    printf '%s\\n' 'StartupWMClass={identifier}'" not in install_text.splitlines():
        raise AssertionError("install.sh missing StartupWMClass line")
    if expect_metadata:
        for expected_line in (
            f"    printf '%s\\n' 'Comment={EXPECTED_ESCAPED_COMMENT}'",
            f"    printf '%s\\n' 'Categories={EXPECTED_CATEGORIES_VALUE}'",
        ):
            if expected_line not in install_text.splitlines():
                raise AssertionError(f"install.sh missing line {expected_line!r}")
    else:
        if "Comment=" in install_text or "Categories=" in install_text:
            raise AssertionError("install.sh unexpectedly emitted Comment= or Categories= when absent")

    evidence = [
        f"bundle-linux exited 0 with steps {list(LINUX_STEPS)}, sha256={actual_sha[:12]}..., "
        f"metadata={want_meta}, zero WARN/ERROR, no extra paths.",
        verify_desktop_file_validate(desktop_path, runner=validator_runner),
    ]

    metainfo_bytes = None
    if expect_metadata:
        metainfo_path = unpack_app / metainfo_rel
        if not metainfo_path.is_file():
            raise AssertionError(f"Unpacked tarball missing {metainfo_rel}")
        if tar_modes.get(f"{name}.app/{metainfo_rel}") not in (None, 0o644):
            raise AssertionError(
                f"Tarball {metainfo_rel} mode expected 0o644, got {oct(tar_modes[f'{name}.app/{metainfo_rel}'])}"
            )
        metainfo_bytes = metainfo_path.read_bytes()
        verify_metainfo_xml(
            metainfo_bytes.decode("utf-8"),
            expected_id=identifier,
            expected_name=name,
            expected_version=version,
        )
        evidence.append(verify_appstreamcli_validate(metainfo_path, runner=validator_runner))
    else:
        if (unpack_app / "share/metainfo").exists() or (app / "share/metainfo").exists():
            raise AssertionError("Unexpected share/metainfo directory when metainfo is absent")
        if any(rel.endswith(".metainfo.xml") for rel in tar_files):
            raise AssertionError("Unexpected .metainfo.xml file in tarball when metainfo is absent")
        evidence.append("Verified no share/metainfo directory or .metainfo.xml file in bundle or tarball.")

    return evidence, desktop_bytes, metainfo_bytes, install_bytes


def verify_determinism(first, second):
    first_desktop, first_metainfo, first_install = first
    second_desktop, second_metainfo, second_install = second
    if first_desktop != second_desktop:
        raise AssertionError("Desktop entry bytes differed across two identical runs")
    if first_metainfo != second_metainfo:
        raise AssertionError("Metainfo XML bytes differed across two identical runs")
    if first_install != second_install:
        raise AssertionError("install.sh bytes differed across two identical runs")
    return "Two runs produced byte-identical desktop entry, metainfo XML, and install.sh."


def verify_refusal(
    result,
    *,
    config,
    out_dir,
    expected_field,
    expect_config_refusal,
    allowed_config_paths,
    disallowed_markers,
    planted_content_markers,
):
    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode == 0:
        raise AssertionError(f"Expected non-zero exit code for refused {expected_field}")

    combined = f"{stdout}\n{stderr}"
    compiling = COMPILING_LINE_RE.findall(combined)
    if compiling:
        raise AssertionError(f"Bundle compiled crate(s) {compiling!r} despite refusal")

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
    _check_no_errors(records, xtask_log, forbid_warn=False)

    want_config = norm_path(config)
    config_groups = [
        g for g in _find_groups(records, "build-config-read")
        if norm_path(g.get("fields", {}).get("file", "")) == want_config
    ]
    if len(config_groups) != 1:
        raise AssertionError(
            f"Expected one build-config-read group for {config}, found {len(config_groups)}"
        )
    config_lines = _lines_for_group(records, config_groups[0]["id"])
    if expect_config_refusal:
        expected_info = f"refused: invalid product config field `{expected_field}`"
        if not any(
            line.get("level") == "INFO" and line.get("message") == expected_info
            for line in config_lines
        ):
            raise AssertionError(
                f"Expected INFO refusal line {expected_info!r} inside build-config-read; saw {config_lines!r}"
            )
    else:
        if not any(
            line.get("level") == "DEBUG" and line.get("message") == "linux metadata"
            for line in config_lines
        ):
            raise AssertionError(
                f"Expected build-config-read to read linux metadata before metainfo refusal; saw {config_lines!r}"
            )

    bundle_groups = _find_groups(records, "bundle-linux")
    if len(bundle_groups) != 1:
        raise AssertionError(f"Expected one bundle-linux group, found {len(bundle_groups)}")
    bundle_lines = _lines_for_group(records, bundle_groups[0]["id"])
    if not any(
        line.get("level") == "INFO"
        and (line.get("fields") or {}).get("step") == "config"
        and str(line.get("message", "")).startswith("refused:")
        for line in bundle_lines
    ):
        raise AssertionError(
            f"Expected INFO step=config refusal in bundle-linux; saw {bundle_lines!r}"
        )
    if any(
        line.get("level") == "DEBUG" and line.get("message") == "metadata"
        for line in bundle_lines
    ):
        raise AssertionError("Refused bundle should not emit bundle-linux `metadata` event")

    check_trace_no_extra_paths(
        records,
        allowed_config_paths=allowed_config_paths,
        disallowed_markers=(*disallowed_markers, *planted_content_markers),
        strict_extensions=False,
    )
    check_no_text_leaks(
        {
            "lifecycle.jsonl": lifecycle,
            "xtask.log": xtask_log,
            "stdout": stdout,
            "stderr": stderr,
        },
        planted_content_markers,
    )
    check_no_text_leaks({"xtask.log": xtask_log}, disallowed_markers)

    return [
        f"exit={returncode}; no compile; --out untouched; stderr named {expected_token}; "
        "INFO refusal logged with zero ERROR and zero leaks."
    ]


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
    (Path(results) / "build-xtask.log").write_text(proc.stdout, encoding="utf-8")
    return proc.returncode, proc.stdout


def run_xtask_bundle_linux(source, out_dir, target_dir, *, config=None):
    xtask_log_path = Path(target_dir) / "xtask.log"
    lifecycle_path = Path(target_dir) / "lifecycle.jsonl"
    offset = xtask_log_path.stat().st_size if xtask_log_path.is_file() else 0
    if lifecycle_path.is_file():
        lifecycle_path.unlink()
    env = {
        **os.environ,
        "CARGO_TERM_COLOR": "never",
        "XTASK_LIFECYCLE": XTASK_LIFECYCLE,
    }
    cmd = ["cargo", "xtask", "bundle", "linux"]
    if config is not None:
        cmd.extend(["--config", str(config)])
    cmd.extend(["--out", str(out_dir)])
    proc = subprocess.run(
        cmd,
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


def write_case(
    results,
    name,
    status,
    detail,
    checks_lines,
    *,
    stdout="",
    stderr="",
    lifecycle="",
    xtask_log="",
    extra_files=None,
):
    directory = Path(results) / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "result.txt").write_text(f"{status}\n{detail}\n", encoding="utf-8")
    (directory / "checks.txt").write_text("\n".join(checks_lines) + "\n", encoding="utf-8")
    (directory / "stdout.log").write_text(stdout, encoding="utf-8")
    (directory / "stderr.log").write_text(stderr, encoding="utf-8")
    (directory / "lifecycle.jsonl").write_text(lifecycle, encoding="utf-8")
    (directory / "xtask.log").write_text(xtask_log, encoding="utf-8")
    for rel, content in (extra_files or {}).items():
        path = directory / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    print(f"{name}: {status} - {detail}", flush=True)


def run_refused_case(source, results, target_dir):
    stdout_parts, stderr_parts, lifecycle_parts, xtask_log_parts, checks_lines = [], [], [], [], []
    try:
        for fixture in REFUSAL_FIXTURES:
            with tempfile.TemporaryDirectory(prefix=f"yard-linux-meta-refused-{fixture.label}-") as tmp:
                tmp_path = Path(tmp).resolve()
                config, _config_text, icon_copy, _meta = prepare_config(
                    source,
                    tmp_path / "cfg",
                    fixture.extra_toml,
                    metainfo_rel=fixture.metainfo_rel,
                    metainfo_xml=fixture.metainfo_xml,
                )
                out_dir = tmp_path / f"planted_out_{fixture.label}"
                run = run_xtask_bundle_linux(source, out_dir, target_dir, config=config)
                stdout_parts.append(f"=== {fixture.label} ===\n{run['stdout']}")
                stderr_parts.append(f"=== {fixture.label} ===\n{run['stderr']}")
                if run["lifecycle"]:
                    lifecycle_parts.append(run["lifecycle"].rstrip("\n"))
                if run["xtask_log"]:
                    xtask_log_parts.append(run["xtask_log"].rstrip("\n"))
                disallowed = (
                    str(tmp_path),
                    out_dir.name,
                    icon_copy.name,
                    *fixture.extra_path_markers,
                )
                summary = verify_refusal(
                    run,
                    config=config,
                    out_dir=out_dir,
                    expected_field=fixture.expected_field,
                    expect_config_refusal=fixture.expect_config_refusal,
                    allowed_config_paths=(str(config), str(config.resolve())),
                    disallowed_markers=disallowed,
                    planted_content_markers=fixture.planted_markers,
                )
                checks_lines.extend(f"[{fixture.label}] {line}" for line in summary)
        detail = (
            f"Refused all {len(REFUSAL_FIXTURES)} bad [release.linux] fixtures before compiling, "
            "naming each failing field with --out untouched, INFO-only refusals, and zero leaks."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "linux-metadata-refused",
        status,
        detail,
        checks_lines,
        stdout="\n".join(stdout_parts),
        stderr="\n".join(stderr_parts),
        lifecycle="\n".join(lifecycle_parts) + ("\n" if lifecycle_parts else ""),
        xtask_log="\n".join(xtask_log_parts) + ("\n" if xtask_log_parts else ""),
    )


def run_bundle_case(source, results, arch, target_dir):
    stdout_parts, stderr_parts, lifecycle_parts, xtask_log_parts, checks_lines = [], [], [], [], []
    extra_files = {}
    try:
        product = read_product_toml(Path(source) / "app/yard/product.toml")
        identifier = product["identifier"]
        extra_toml = (
            "[release.linux]\n"
            f"comment = {toml_basic_string(PLANTED_COMMENT)}\n"
            f"categories = [{', '.join(toml_basic_string(c) for c in FULL_CATEGORIES)}]\n"
            f"metainfo = {toml_basic_string(PLANTED_META_REL)}\n"
        )
        with tempfile.TemporaryDirectory(prefix="yard-linux-meta-bundle-") as tmp:
            tmp_path = Path(tmp).resolve()
            config, _config_text, icon_copy, _meta = prepare_config(
                source,
                tmp_path / "cfg",
                extra_toml,
                metainfo_rel=PLANTED_META_REL,
                metainfo_xml=render_metainfo_template(identifier),
            )
            icon_width = png_width(icon_copy)
            planted_content = (
                PLANTED_COMMENT,
                PLANTED_COMMENT_TOKEN,
                EXPECTED_ESCAPED_COMMENT,
                PLANTED_META_SUMMARY,
                PLANTED_META_SUMMARY_TOKEN,
                PLANTED_META_DESC,
                PLANTED_META_DEV_NAME,
                PLANTED_META_CAPTION,
                "<component",
                "<summary",
                "<description",
                "<launchable",
                "<content_rating",
            )
            runs_bytes = []
            for idx in (1, 2):
                out_dir = tmp_path / f"planted_out_run{idx}"
                unpack_dir = tmp_path / f"unpack_run{idx}"
                run = run_xtask_bundle_linux(source, out_dir, target_dir, config=config)
                stdout_parts.append(f"=== run-{idx} ===\n{run['stdout']}")
                stderr_parts.append(f"=== run-{idx} ===\n{run['stderr']}")
                if run["lifecycle"]:
                    lifecycle_parts.append(run["lifecycle"].rstrip("\n"))
                if run["xtask_log"]:
                    xtask_log_parts.append(run["xtask_log"].rstrip("\n"))
                disallowed = (
                    str(tmp_path),
                    out_dir.name,
                    icon_copy.name,
                    PLANTED_META_DIR,
                    PLANTED_META_FILE,
                )
                evidence, desktop_bytes, metainfo_bytes, install_bytes = verify_bundle_run(
                    run,
                    arch=arch,
                    product=product,
                    config=config,
                    out_dir=out_dir,
                    unpack_dir=unpack_dir,
                    icon_width=icon_width,
                    expect_metadata=True,
                    allowed_config_paths=(str(config), str(config.resolve())),
                    disallowed_markers=disallowed,
                    planted_content_markers=planted_content,
                )
                checks_lines.extend(f"[run-{idx}] {line}" for line in evidence)
                runs_bytes.append((desktop_bytes, metainfo_bytes, install_bytes))
                if idx == 1 and metainfo_bytes is not None:
                    extra_files[f"{identifier}.metainfo.xml"] = metainfo_bytes

            checks_lines.append(verify_determinism(runs_bytes[0], runs_bytes[1]))

        detail = (
            "Bundled Linux tarball with escaped Comment, Utility;Office; Categories, StartupWMClass, "
            "and rendered AppStream metainfo; desktop-file-validate and appstreamcli validate --no-net "
            "passed; metadata trace had counts with no extra paths or planted comment; two runs were "
            "byte-identical."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "linux-metadata-bundle",
        status,
        detail,
        checks_lines,
        stdout="\n".join(stdout_parts),
        stderr="\n".join(stderr_parts),
        lifecycle="\n".join(lifecycle_parts) + ("\n" if lifecycle_parts else ""),
        xtask_log="\n".join(xtask_log_parts) + ("\n" if xtask_log_parts else ""),
        extra_files=extra_files,
    )


def run_absent_case(source, results, arch, target_dir):
    checks_lines = []
    run = {"stdout": "", "stderr": "", "lifecycle": "", "xtask_log": ""}
    try:
        default_config = Path(source) / "app/yard/product.toml"
        product = read_product_toml(default_config)
        icon_path = (default_config.parent / product["icon"]).resolve()
        icon_width = png_width(icon_path)
        with tempfile.TemporaryDirectory(prefix="yard-linux-meta-absent-") as tmp:
            tmp_path = Path(tmp).resolve()
            out_dir = tmp_path / "planted_out_absent"
            unpack_dir = tmp_path / "unpack_absent"
            run = run_xtask_bundle_linux(source, out_dir, target_dir, config=None)
            disallowed = (str(tmp_path), out_dir.name, icon_path.name)
            checks_lines, _desktop, _metainfo, _install = verify_bundle_run(
                run,
                arch=arch,
                product=product,
                config=default_config.resolve(),
                out_dir=out_dir,
                unpack_dir=unpack_dir,
                icon_width=icon_width,
                expect_metadata=False,
                allowed_config_paths=(str(default_config), str(default_config.resolve())),
                disallowed_markers=disallowed,
                planted_content_markers=(),
            )
        detail = (
            "Unchanged app/yard/product.toml bundled on Linux with StartupWMClass only (no Comment, "
            "no Categories, no share/metainfo), desktop-file-validate passed, and metadata trace "
            "logged zero counts with no extra paths."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "linux-metadata-absent",
        status,
        detail,
        checks_lines,
        stdout=run["stdout"],
        stderr=run["stderr"],
        lifecycle=run["lifecycle"],
        xtask_log=run["xtask_log"],
    )


def main(source, results):
    if not is_linux_host():
        print("linux-flatpak: no cases for this host OS; skipping.", flush=True)
        return
    source = Path(source).resolve()
    results = Path(results).resolve()
    results.mkdir(parents=True, exist_ok=True)
    arch = host_arch()
    target_dir = target_dir_for(source)

    build_code, _ = build_xtask(source, results)
    if build_code != 0:
        detail = f"Building xtask failed with exit {build_code}. See build-xtask.log."
        for case in LINUX_CASES:
            write_case(results, case, "FAIL", detail, [detail])
        return

    run_refused_case(source, results, target_dir)
    run_bundle_case(source, results, arch, target_dir)
    run_absent_case(source, results, arch, target_dir)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: checks.py <yard-source> <results-dir>")
    main(sys.argv[1], sys.argv[2])
