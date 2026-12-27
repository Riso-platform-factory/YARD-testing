"""Unit tests for features/os-permissions/checks.py and report.py."""

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
import zipfile

FEATURE_DIR = Path(__file__).resolve().parent
REPO = FEATURE_DIR.parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checks = load_module("os_permissions_checks", FEATURE_DIR / "checks.py")
report_mod = load_module("os_permissions_report", FEATURE_DIR / "report.py")
features_mod = load_module("yard_features", REPO / "scripts/features.py")


def make_png(width, height=None):
    height = width if height is None else height
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + b"\x00" * 4


def jsonl(records):
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records)


class OsPermissionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def make_fake_source(self, icon_rel="icon.png", icon_width=1024):
        source = self.root / "yard"
        yard_dir = source / "app/yard"
        yard_dir.mkdir(parents=True, exist_ok=True)
        icon_file = yard_dir / icon_rel
        icon_file.parent.mkdir(parents=True, exist_ok=True)
        icon_file.write_bytes(make_png(icon_width))
        (yard_dir / "product.toml").write_text(
            'name = "yard"\n'
            'version = "0.1.0"\n'
            'identifier = "vn.risotech.yard"\n'
            'url_scheme = "yard"\n'
            f'icon = "{icon_rel}"\n',
            encoding="utf-8",
        )
        return source

    def refusal_result(self, system, config, field, *, stdout="", stderr=None, extra_records=(), xtask_log=""):
        if stderr is None:
            stderr = (
                "    Finished `dev` profile [unoptimized] target(s) in 0.05s\n"
                f"     Running `target/debug/xtask bundle {system}`\n"
                f"config: product config {config}: `{field}` must be a non-empty string\n"
            )
        records = [
            {"kind": "run-start", "t": 1, "name": "xtask", "version": "0.1.0", "os": system},
            {"kind": "group-start", "t": 2, "id": 1, "parent": None, "name": f"bundle-{system}",
             "fields": {"config": str(config), "dev": False}},
            {"kind": "group-start", "t": 3, "id": 2, "parent": 1, "name": "build-config-read",
             "fields": {"file": str(config)}},
            {"kind": "line", "t": 4, "group": 2, "level": "INFO", "target": "yard_build_config::config",
             "message": f"refused: invalid product config field `{field}`", "fields": {}},
            {"kind": "group-end", "t": 5, "id": 2, "outcome": "success"},
            {"kind": "line", "t": 6, "group": 1, "level": "INFO", "target": "xtask::dev::bundle",
             "message": f"refused: product config {config}: `{field}` must be a non-empty string",
             "fields": {"step": "config"}},
            {"kind": "group-end", "t": 7, "id": 1, "outcome": "success"},
            *extra_records,
            {"kind": "run-end", "t": 8},
        ]
        return {
            "returncode": 1,
            "stdout": stdout,
            "stderr": stderr,
            "lifecycle": jsonl(records),
            "xtask_log": xtask_log,
        }

    def make_linux_bundle(self, out_dir, arch="x86_64", icon_width=1024, extra_files=None, mutate_file=None):
        out_dir.mkdir(parents=True, exist_ok=True)
        app = out_dir / "yard.app"
        files = {
            "bin/yard": b"\x7fELF" + b"\x00" * 64,
            "install.sh": b"#!/bin/sh\necho installed\n",
            "share/applications/vn.risotech.yard.desktop": (
                "[Desktop Entry]\n"
                "Version=1.0\n"
                "Type=Application\n"
                "Name=yard\n"
                "Exec=yard %U\n"
                "TryExec=yard\n"
                "Icon=vn.risotech.yard\n"
                "StartupNotify=true\n"
                "MimeType=x-scheme-handler/yard;\n"
            ).encode("utf-8"),
            "share/icons/hicolor/512x512/apps/vn.risotech.yard.png": make_png(512),
            **{name: f"notice {name}\n".encode("utf-8") for name in checks.NOTICES},
        }
        if icon_width >= 1024:
            files["share/icons/hicolor/1024x1024/apps/vn.risotech.yard.png"] = make_png(1024)
        if extra_files:
            files.update(extra_files)
        if mutate_file:
            rel, content = mutate_file
            files[rel] = content
        for rel, data in files.items():
            path = app / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if rel in ("bin/yard", "install.sh"):
                os.chmod(path, 0o755)
        archive = out_dir / f"yard-0.1.0-linux-{arch}.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for rel, data in sorted(files.items()):
                info = tarfile.TarInfo(name=f"yard.app/{rel}")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        return archive, digest

    def make_windows_bundle(self, out_dir, arch="x86_64", installer_bytes=None, extra_zip=None, exe_bytes=None):
        out_dir.mkdir(parents=True, exist_ok=True)
        installer = out_dir / f"yard-0.1.0-{arch}-setup.exe"
        installer.write_bytes(b"MZ\x90\x00inno-installer-stub" if installer_bytes is None else installer_bytes)
        zip_path = out_dir / f"yard-0.1.0-windows-{arch}.zip"
        symbols = out_dir / f"yard-0.1.0-windows-{arch}-symbols"
        symbols.mkdir()
        (symbols / "yard.pdb").write_bytes(b"test pdb")
        entries = {
            "yard/yard.exe": b"MZ\x90\x00yard-exe-stub" if exe_bytes is None else exe_bytes,
            **{f"yard/{name}": f"notice {name}\n".encode("utf-8") for name in checks.NOTICES},
        }
        if extra_zip:
            entries.update(extra_zip)
        with zipfile.ZipFile(zip_path, "w") as archive:
            for rel, data in sorted(entries.items()):
                archive.writestr(rel, data)
        return (
            installer,
            hashlib.sha256(installer.read_bytes()).hexdigest(),
            zip_path,
            hashlib.sha256(zip_path.read_bytes()).hexdigest(),
        )

    def valid_lifecycle(self, system, config, counts=None, extra_records=()):
        counts = {"descriptions": 2, "localizations": 1, "resources": 2} if counts is None else counts
        return jsonl([
            {"kind": "run-start", "t": 1, "name": "xtask", "version": "0.1.0", "os": system},
            {"kind": "group-start", "t": 2, "id": 1, "parent": None, "name": f"bundle-{system}",
             "fields": {"config": str(config), "dev": False}},
            {"kind": "group-start", "t": 3, "id": 2, "parent": 1, "name": "build-config-read",
             "fields": {"file": str(config)}},
            {"kind": "line", "t": 4, "group": 2, "level": "DEBUG", "target": "yard_build_config::config",
             "message": "permissions", "fields": counts},
            {"kind": "group-end", "t": 5, "id": 2, "outcome": "success"},
            *extra_records,
            {"kind": "group-end", "t": 6, "id": 1, "outcome": "success"},
            {"kind": "run-end", "t": 7},
        ])

    def test_prepare_config_copies_icon_and_keeps_relative_path(self):
        for icon_rel in ("icon.png", "assets/app-icon.png"):
            with self.subTest(icon_rel=icon_rel):
                source = self.make_fake_source(icon_rel=icon_rel, icon_width=512)
                cfg_dir = self.root / f"cfg-{icon_rel.replace('/', '-')}"
                config, text, icon_copy = checks.prepare_config(source, cfg_dir, checks.VALID_SECTION)
                self.assertEqual(config, cfg_dir / "product.toml")
                self.assertEqual(icon_copy, cfg_dir / "icon.png")
                self.assertTrue(icon_copy.is_file())
                self.assertEqual(checks.png_width(icon_copy), 512)
                self.assertIn('icon = "icon.png"', text)
                self.assertIn("[permissions.macos.localizations.vi]", text)

    def test_verify_refusal_passes_on_linux_and_windows(self):
        source = self.make_fake_source()
        for system in ("linux", "windows"):
            for fixture in checks.REFUSAL_FIXTURES:
                with self.subTest(system=system, fixture=fixture.label):
                    cfg_dir = self.root / f"refuse-{system}-{fixture.label}"
                    config, text, icon = checks.prepare_config(source, cfg_dir, fixture.extra_toml)
                    out_dir = cfg_dir / "out"
                    run = self.refusal_result(system, config, fixture.expected_field)
                    lines = checks.verify_refusal(
                        run,
                        system=system,
                        config=config,
                        icon_path=icon,
                        config_text=text,
                        out_dir=out_dir,
                        expected_field=fixture.expected_field,
                        planted_markers=fixture.planted_markers,
                    )
                    self.assertTrue(lines)

    def test_verify_refusal_rejects_compile_output_missing_field_errors_and_leaks(self):
        source = self.make_fake_source()
        fixture = checks.REFUSAL_FIXTURES[0]
        cfg_dir = self.root / "refuse-neg"
        config, text, icon = checks.prepare_config(source, cfg_dir, fixture.extra_toml)
        out_dir = cfg_dir / "out"

        scenarios = (
            "zero-exit",
            "compiled-yard",
            "compiled-other",
            "ran-step",
            "created-out",
            "missing-field",
            "trace-error",
            "log-error",
            "missing-config-info",
            "line-leaks-config-name",
            "leaked-description-stderr",
            "leaked-comment-log",
            "leaked-config-line-stdout",
            "leaked-icon-path",
        )
        for scenario in scenarios:
            with self.subTest(scenario=scenario):
                run = self.refusal_result("linux", config, fixture.expected_field)
                case_out = out_dir
                if scenario == "zero-exit":
                    run["returncode"] = 0
                elif scenario == "compiled-yard":
                    run["stderr"] = "   Compiling yard v0.1.0\n" + run["stderr"]
                elif scenario == "compiled-other":
                    run["stderr"] = "   Compiling yard_shell v0.1.0\n" + run["stderr"]
                elif scenario == "ran-step":
                    run["stdout"] = "stages\n"
                elif scenario == "created-out":
                    case_out = self.root / "created-out"
                    case_out.mkdir(exist_ok=True)
                elif scenario == "missing-field":
                    run["stderr"] = "config: refused\n"
                elif scenario == "trace-error":
                    run = self.refusal_result(
                        "linux",
                        config,
                        fixture.expected_field,
                        extra_records=[{"kind": "line", "t": 7, "group": 1, "level": "ERROR",
                                        "target": "xtask", "message": "failed", "fields": {}}],
                    )
                elif scenario == "log-error":
                    run["xtask_log"] = "2026-12-14T00:00:00Z ERROR [xtask] unexpected\n"
                elif scenario == "missing-config-info":
                    run["lifecycle"] = run["lifecycle"].replace(
                        f"refused: invalid product config field `{fixture.expected_field}`",
                        "something else",
                    )
                elif scenario == "line-leaks-config-name":
                    run = self.refusal_result(
                        "linux",
                        config,
                        fixture.expected_field,
                        extra_records=[{"kind": "line", "t": 4, "group": 2, "level": "DEBUG",
                                        "target": "yard_build_config", "message": f"read {config.name}",
                                        "fields": {}}],
                    )
                elif scenario == "leaked-description-stderr":
                    run["stderr"] += fixture.planted_markers[0] + "\n"
                elif scenario == "leaked-comment-log":
                    run["xtask_log"] = f"2026-12-14T00:00:00Z INFO [xtask] {fixture.planted_markers[1]}\n"
                elif scenario == "leaked-config-line-stdout":
                    run["stdout"] = 'NSCameraUsageDescription = ""\n'
                elif scenario == "leaked-icon-path":
                    run["stderr"] += f"icon at {icon}\n"
                with self.assertRaises(AssertionError):
                    checks.verify_refusal(
                        run,
                        system="linux",
                        config=config,
                        icon_path=icon,
                        config_text=text,
                        out_dir=case_out,
                        expected_field=fixture.expected_field,
                        planted_markers=fixture.planted_markers,
                    )

    def test_verify_ignored_linux_checks_layout_digests_counts_and_leaks(self):
        source = self.make_fake_source()
        cfg_dir = self.root / "valid-linux"
        config, text, icon = checks.prepare_config(source, cfg_dir, checks.VALID_SECTION)
        out_dir = cfg_dir / "out"
        archive, digest = self.make_linux_bundle(out_dir)
        stdout = "\n".join([*checks.LINUX_STEPS, f"sha256 {digest}", str(archive)]) + "\n"
        run = {
            "returncode": 0,
            "stdout": stdout,
            "stderr": "",
            "lifecycle": self.valid_lifecycle("linux", config),
            "xtask_log": "2026-12-14T00:00:00Z INFO [yard_log::diagnostic_log] xtask 0.1.0 starting\n",
        }
        evidence = checks.verify_ignored(
            run,
            system="linux",
            arch="x86_64",
            config=config,
            icon_path=icon,
            icon_width=1024,
            config_text=text,
            out_dir=out_dir,
            planted_markers=checks.VALID_MARKERS,
        )
        self.assertEqual(len(evidence), 2)

        for scenario in (
            "bad-sha",
            "wrong-counts",
            "leftover-staging",
            "extra-plist",
            "leaked-vi-utf8",
            "leaked-en-utf16le",
            "leaked-key-in-desktop",
            "leaked-text-in-stdout",
            "trace-error",
        ):
            with self.subTest(scenario=scenario):
                case_out = self.root / f"valid-linux-{scenario}"
                extra = None
                mutate = None
                if scenario == "extra-plist":
                    extra = {"Info.plist": b"<plist/>"}
                elif scenario == "leaked-vi-utf8":
                    mutate = ("bin/yard", b"\x7fELF" + checks.VALID_MARKERS[2].encode("utf-8"))
                elif scenario == "leaked-en-utf16le":
                    mutate = ("bin/yard", b"\x7fELF" + checks.VALID_MARKERS[0].encode("utf-16le"))
                elif scenario == "leaked-key-in-desktop":
                    mutate = (
                        "share/applications/vn.risotech.yard.desktop",
                        b"[Desktop Entry]\nName=yard\nIcon=vn.risotech.yard\n"
                        b"MimeType=x-scheme-handler/yard;\nNSCameraUsageDescription=x\n",
                    )
                case_archive, case_digest = self.make_linux_bundle(
                    case_out, extra_files=extra, mutate_file=mutate
                )
                if scenario == "leftover-staging":
                    (case_out / ".yard-staging-123").mkdir()
                shown_digest = ("0" * 64) if scenario == "bad-sha" else case_digest
                case_stdout = "\n".join([*checks.LINUX_STEPS, f"sha256 {shown_digest}", str(case_archive)]) + "\n"
                if scenario == "leaked-text-in-stdout":
                    case_stdout += checks.VALID_MARKERS[1] + "\n"
                counts = {"descriptions": 1, "localizations": 1, "resources": 2} if scenario == "wrong-counts" else None
                extra_records = (
                    [{"kind": "line", "t": 5, "group": 1, "level": "ERROR", "target": "xtask", "message": "boom", "fields": {}}]
                    if scenario == "trace-error"
                    else ()
                )
                case_run = {
                    "returncode": 0,
                    "stdout": case_stdout,
                    "stderr": "",
                    "lifecycle": self.valid_lifecycle("linux", config, counts=counts, extra_records=extra_records),
                    "xtask_log": "",
                }
                with self.assertRaises(AssertionError):
                    checks.verify_ignored(
                        case_run,
                        system="linux",
                        arch="x86_64",
                        config=config,
                        icon_path=icon,
                        icon_width=1024,
                        config_text=text,
                        out_dir=case_out,
                        planted_markers=checks.VALID_MARKERS,
                    )

    def test_verify_ignored_windows_checks_installer_zip_digests_and_leaks(self):
        source = self.make_fake_source()
        cfg_dir = self.root / "valid-windows"
        config, text, icon = checks.prepare_config(source, cfg_dir, checks.VALID_SECTION)
        out_dir = cfg_dir / "out"
        installer, inst_sha, zip_path, zip_sha = self.make_windows_bundle(out_dir)
        stdout = "\n".join([
            *checks.WINDOWS_STEPS,
            f"sha256 {inst_sha}",
            str(installer),
            f"sha256 {zip_sha}",
            str(zip_path),
            str(out_dir / "yard-0.1.0-windows-x86_64-symbols"),
        ]) + "\n"
        run = {
            "returncode": 0,
            "stdout": stdout,
            "stderr": "",
            "lifecycle": self.valid_lifecycle("windows", config),
            "xtask_log": "",
        }
        evidence = checks.verify_ignored(
            run,
            system="windows",
            arch="x86_64",
            config=config,
            icon_path=icon,
            icon_width=1024,
            config_text=text,
            out_dir=out_dir,
            planted_markers=checks.VALID_MARKERS,
        )
        self.assertEqual(len(evidence), 2)

        for scenario in ("leaked-in-installer-utf16", "leaked-in-exe-vi", "extra-lproj-in-zip", "missing-step"):
            with self.subTest(scenario=scenario):
                case_out = self.root / f"valid-win-{scenario}"
                inst_bytes = None
                exe_bytes = None
                extra_zip = None
                if scenario == "leaked-in-installer-utf16":
                    inst_bytes = b"MZ" + checks.VALID_MARKERS[0].encode("utf-16le")
                elif scenario == "leaked-in-exe-vi":
                    exe_bytes = b"MZ" + checks.VALID_MARKERS[3].encode("utf-8")
                elif scenario == "extra-lproj-in-zip":
                    extra_zip = {"yard/vi.lproj/InfoPlist.strings": b""}
                inst, isha, zpath, zsha = self.make_windows_bundle(
                    case_out, installer_bytes=inst_bytes, exe_bytes=exe_bytes, extra_zip=extra_zip
                )
                steps = checks.WINDOWS_STEPS[:-1] if scenario == "missing-step" else checks.WINDOWS_STEPS
                case_stdout = "\n".join([*steps, f"sha256 {isha}", str(inst), f"sha256 {zsha}", str(zpath)]) + "\n"
                case_run = {
                    "returncode": 0,
                    "stdout": case_stdout,
                    "stderr": "",
                    "lifecycle": self.valid_lifecycle("windows", config),
                    "xtask_log": "",
                }
                with self.assertRaises(AssertionError):
                    checks.verify_ignored(
                        case_run,
                        system="windows",
                        arch="x86_64",
                        config=config,
                        icon_path=icon,
                        icon_width=1024,
                        config_text=text,
                        out_dir=case_out,
                        planted_markers=checks.VALID_MARKERS,
                    )

    def test_read_log_delta_handles_missing_append_and_rotation(self):
        log_path = self.root / "xtask.log"
        self.assertEqual(checks.read_log_delta(log_path, 0), "")
        log_path.write_text("line1\n", encoding="utf-8")
        offset = log_path.stat().st_size
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write("line2\n")
        self.assertEqual(checks.read_log_delta(log_path, offset), "line2\n")
        # Rotated/truncated file smaller than previous offset reads from start.
        log_path.write_text("new\n", encoding="utf-8")
        self.assertEqual(checks.read_log_delta(log_path, offset + 100), "new\n")

    def test_report_summarizes_pass_and_preserves_failures(self):
        feature = json.loads((FEATURE_DIR / "feature.json").read_text(encoding="utf-8"))
        for os_name in ("linux", "windows"):
            fake = SimpleNamespace(
                read_case=lambda name, os_n: {
                    "case": name,
                    "status": "PASS" if name == "permissions-refused" else "FAIL",
                    "detail": "Original failure detail",
                    "evidence": [],
                }
            )
            rows = report_mod.rows(fake, feature, os_name)
            self.assertEqual(len(rows), 2)
            self.assertIn(f"bundle {os_name}", rows[0]["detail"])
            self.assertEqual(rows[1]["detail"], "Original failure detail")

    def test_feature_registration_and_no_issues(self):
        plan = features_mod.selected_features("os-permissions")
        self.assertEqual(len(plan), 1)
        feature = plan[0]
        self.assertIsNone(feature["tour"])
        self.assertEqual(feature["no_app_cases"], ["permissions-refused", "permissions-ignored"])
        self.assertEqual(features_mod.issue_matrix(plan), [])
        listed = (REPO / "features.txt").read_text(encoding="utf-8").strip().split(",")
        self.assertIn("os-permissions", listed)
        workflow = (REPO / ".github/workflows/runner-tests.yml").read_text(encoding="utf-8")
        self.assertIn(",os-permissions", workflow)


if __name__ == "__main__":
    unittest.main()
