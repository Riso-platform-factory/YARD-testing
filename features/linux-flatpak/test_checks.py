"""Unit tests for features/linux-flatpak/checks.py and report.py."""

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
from unittest.mock import patch

FEATURE_DIR = Path(__file__).resolve().parent
REPO = FEATURE_DIR.parents[1]
EXPECTED_COMMIT = "86ccc195b866f5d751b8ef8f689065503adbe0fd"
PORTAL_ERROR_TARGET = "gpui_platform_linux::linux::platform"
PORTAL_ERROR_MESSAGE = "Failed to open with dbus: ZBus Error: I/O error: failed to read from socket"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checks = load_module("linux_flatpak_checks", FEATURE_DIR / "checks.py")
report_mod = load_module("linux_flatpak_report", FEATURE_DIR / "report.py")
features_mod = load_module("yard_features", REPO / "scripts/features.py")


def make_png(width, height=None):
    height = width if height is None else height
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + b"\x00" * 4


def jsonl(records):
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records)


def seed_root_refusal(out_dir):
    (out_dir / 'root-refusal-exit.txt').write_text('1\n')
    (out_dir / 'root-refusal-stderr.log').write_text(
        'yard cannot run as root. Set YARD_ALLOW_ROOT=true to allow it.\n')
    (out_dir / 'root-refusal-stdout.log').write_text('')


def rendered_metainfo(
    *,
    identifier="vn.risotech.yard",
    name="yard",
    version="0.1.0",
    launchable=None,
    date=checks.PLANTED_RELEASE_DATE,
    dev_name=checks.PLANTED_META_DEV_NAME,
    summary=checks.PLANTED_META_SUMMARY,
    extra_xml="",
):
    launchable = f"{identifier}.desktop" if launchable is None else launchable
    date_attr = f' date="{date}"' if date is not None else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<component type="desktop-application">\n'
        f"  <id>{identifier}</id>\n"
        f"  <metadata_license>{checks.PLANTED_META_LICENSE}</metadata_license>\n"
        f"  <project_license>{checks.PLANTED_PROJECT_LICENSE}</project_license>\n"
        f"  <name>{name}</name>\n"
        f"  <summary>{summary}</summary>\n"
        "  <description>\n"
        f"    <p>{checks.PLANTED_META_DESC}</p>\n"
        "  </description>\n"
        f'  <launchable type="desktop-id">{launchable}</launchable>\n'
        f'  <url type="homepage">{checks.PLANTED_META_URL}</url>\n'
        f'  <developer id="{checks.PLANTED_META_DEV_ID}">\n'
        f"    <name>{dev_name}</name>\n"
        "  </developer>\n"
        "  <screenshots>\n"
        '    <screenshot type="default">\n'
        f"      <caption>{checks.PLANTED_META_CAPTION}</caption>\n"
        f'      <image type="source" width="1280" height="720">{checks.PLANTED_META_IMAGE}</image>\n'
        "    </screenshot>\n"
        "  </screenshots>\n"
        '  <content_rating type="oars-1.1"/>\n'
        "  <releases>\n"
        f'    <release version="{version}"{date_attr}>\n'
        "      <description>\n"
        f"        <p>{checks.PLANTED_RELEASE_DESC}</p>\n"
        "      </description>\n"
        "    </release>\n"
        "  </releases>\n"
        f"{extra_xml}"
        "</component>\n"
    )


class LinuxFlatpakTests(unittest.TestCase):
    def test_container_root_opt_in_is_per_app_start_and_refusal_is_required(self):
        for fmt in ('deb', 'rpm'):
            script = checks.build_container_lifecycle_script(fmt)
            self.assertIn('YARD_ALLOW_ROOT=true "/usr/bin/$2"', script)
            self.assertNotIn('export YARD_ALLOW_ROOT', script)
            self.assertIn('unset YARD_ALLOW_ROOT;', script)
            self.assertLess(script.index('phase: root-refusal-without-opt-in'), script.index('run_app_probe "v1-declared-deps"'))
            self.assertEqual(script.count('YARD_ALLOW_ROOT=true "/usr/bin/$2"'), 1)
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary)
            seed_root_refusal(out)
            self.assertEqual(checks.verify_root_refusal(out, 'yard')['exit_code'], 1)
            for filename, bad in (
                ('root-refusal-exit.txt', '0\n'),
                ('root-refusal-exit.txt', '124\n'),
                ('root-refusal-stderr.log', 'different error\n'),
                ('root-refusal-stdout.log', 'unexpected output\n'),
            ):
                seed_root_refusal(out)
                (out / filename).write_text(bad)
                with self.subTest(filename=filename, bad=bad), self.assertRaises(AssertionError):
                    checks.verify_root_refusal(out, 'yard')
            seed_root_refusal(out)
            (out / 'root-refusal-exit.txt').unlink()
            with self.assertRaises(AssertionError):
                checks.verify_root_refusal(out, 'yard')

    def test_negative_root_probe_unsets_inherited_opt_in_and_rejects_wrong_behaviour(self):
        import subprocess
        import shlex
        with tempfile.TemporaryDirectory() as temporary:
            out = Path(temporary)
            # Fake commands exercise the shell on non-root/non-Linux hosts.
            for name, body in (('id', 'echo 0'), ('timeout', 'shift; exec "$@"')):
                command = out / name
                command.write_text('#!/bin/sh\n' + body + '\n')
                command.chmod(0o755)
            app = out / 'fake-app'
            message = 'yard cannot run as root. Set YARD_ALLOW_ROOT=true to allow it.'
            env = dict(os.environ, PATH=str(out) + os.pathsep + os.environ['PATH'],
                       YARD_ALLOW_ROOT='true', APP_DISPLAY_NAME='yard')
            snippet = checks.build_root_refusal_probe(shlex.quote(str(app)), out, out / 'home')
            for extra, code, expected_success in (
                ('', 1, True), ('', 0, False),
                ('mkdir -p "$YARD_HOME"', 1, False), ('echo unwanted', 1, False),
            ):
                app.write_text('#!/bin/sh\n[ -z "${YARD_ALLOW_ROOT+x}" ] || exit 99\n' +
                               extra + '\nprintf "%s\\n" ' + shlex.quote(message) +
                               ' >&2\nexit ' + str(code) + '\n')
                app.chmod(0o755)
                result = subprocess.run(['sh', '-ec', snippet], env=env, text=True,
                                        capture_output=True, timeout=5)
                self.assertEqual(result.returncode == 0, expected_success, result.stderr)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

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

    def make_linux_bundle(
        self,
        out_dir,
        *,
        arch="x86_64",
        icon_width=1024,
        with_metadata=True,
        desktop_text=None,
        metainfo_text=None,
        install_text=None,
        extra_files=None,
        mutate_tar_file=None,
    ):
        out_dir.mkdir(parents=True, exist_ok=True)
        app = out_dir / "yard.app"
        if desktop_text is None:
            desktop_lines = [
                "[Desktop Entry]",
                "Version=1.0",
                "Type=Application",
                "Name=yard",
                "Exec=yard %U",
                "TryExec=yard",
                "Icon=vn.risotech.yard",
                "StartupNotify=true",
                "StartupWMClass=vn.risotech.yard",
                "MimeType=x-scheme-handler/yard;",
            ]
            if with_metadata:
                desktop_lines.append(f"Comment={checks.EXPECTED_ESCAPED_COMMENT}")
                desktop_lines.append(f"Categories={checks.EXPECTED_CATEGORIES_VALUE}")
            desktop_text = "\n".join(desktop_lines) + "\n"
        if install_text is None:
            install_lines = [
                "#!/bin/sh",
                "    printf '%s\\n' '[Desktop Entry]'",
                "    printf '%s\\n' 'StartupWMClass=vn.risotech.yard'",
            ]
            if with_metadata:
                install_lines.append(f"    printf '%s\\n' 'Comment={checks.EXPECTED_ESCAPED_COMMENT}'")
                install_lines.append(f"    printf '%s\\n' 'Categories={checks.EXPECTED_CATEGORIES_VALUE}'")
            install_text = "\n".join(install_lines) + "\n"

        files = {
            "bin/yard": b"\x7fELF" + b"\x00" * 64,
            "install.sh": install_text.encode("utf-8"),
            "share/applications/vn.risotech.yard.desktop": desktop_text.encode("utf-8"),
            "share/icons/hicolor/512x512/apps/vn.risotech.yard.png": make_png(512),
            **{name: f"notice {name}\n".encode("utf-8") for name in checks.NOTICES},
        }
        if icon_width >= 1024:
            files["share/icons/hicolor/1024x1024/apps/vn.risotech.yard.png"] = make_png(1024)
        if with_metadata:
            xml = rendered_metainfo() if metainfo_text is None else metainfo_text
            files["share/metainfo/vn.risotech.yard.metainfo.xml"] = xml.encode("utf-8")
        if extra_files:
            files.update(extra_files)

        for rel, data in files.items():
            path = app / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if os.name != "nt":
                os.chmod(path, 0o755 if rel in ("bin/yard", "install.sh") else 0o644)

        tar_files = dict(files)
        if mutate_tar_file is not None:
            rel, data = mutate_tar_file
            tar_files[rel] = data

        archive = out_dir / f"yard-0.1.0-linux-{arch}.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for rel, data in sorted(tar_files.items()):
                info = tarfile.TarInfo(name=f"yard.app/{rel}")
                info.size = len(data)
                info.mode = 0o755 if rel in ("bin/yard", "install.sh") else 0o644
                tar.addfile(info, io.BytesIO(data))
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        return archive, digest

    def valid_bundle_result(
        self,
        config,
        archive,
        digest,
        *,
        with_metadata=True,
        include_span_config=True,
        metadata_fields=None,
        extra_records=(),
        xtask_log="2026-12-14T15:51:25+00:00 INFO  [yard_log::diagnostic_log] xtask 0.1.0 (dev.yard.xtask) starting\n",
        stderr="",
    ):
        meta = (
            {"categories": 2, "comment": True, "metainfo": True}
            if with_metadata
            else {"categories": 0, "comment": False, "metainfo": False}
        )
        if metadata_fields is not None:
            meta = metadata_fields
        span_fields = {"dev": False}
        if include_span_config:
            span_fields["config"] = str(config)
        records = [
            {"kind": "run-start", "t": 1, "name": "xtask", "version": "0.1.0", "os": "linux"},
            {"kind": "group-start", "t": 2, "id": 1, "parent": None, "name": "bundle-linux", "fields": span_fields},
            {"kind": "line", "t": 3, "group": 1, "level": "DEBUG", "target": "xtask::dev::bundle::linux",
             "message": "arguments", "fields": {}},
            {"kind": "line", "t": 4, "group": 1, "level": "DEBUG", "target": "xtask::dev::bundle",
             "message": "package", "fields": {"package": "yard", "binary": "yard", "config": str(config)}},
            {"kind": "group-start", "t": 5, "id": 2, "parent": 1, "name": "build-config-read",
             "fields": {"file": str(config)}},
            {"kind": "line", "t": 6, "group": 2, "level": "DEBUG", "target": "yard_build_config::config",
             "message": "icon", "fields": {"width": 1024, "height": 1024}},
        ]
        if with_metadata:
            records.append(
                {"kind": "line", "t": 7, "group": 2, "level": "DEBUG", "target": "yard_build_config::config",
                 "message": "linux metadata", "fields": meta}
            )
        records.extend([
            {"kind": "group-end", "t": 8, "id": 2, "outcome": "success"},
            {"kind": "line", "t": 9, "group": 1, "level": "DEBUG", "target": "xtask::dev::bundle::linux",
             "message": "metadata", "fields": meta},
            {"kind": "line", "t": 10, "group": 1, "level": "DEBUG", "target": "xtask::dev::bundle::linux",
             "message": "archived", "fields": {"sha256": digest}},
            *extra_records,
            {"kind": "group-end", "t": 11, "id": 1, "outcome": "success"},
            {"kind": "run-end", "t": 12},
        ])
        stdout = "\n".join((*checks.LINUX_STEPS, f"sha256 {digest}", str(archive))) + "\n"
        return {
            "returncode": 0,
            "stdout": stdout,
            "stderr": stderr,
            "lifecycle": jsonl(records),
            "xtask_log": xtask_log,
        }

    def refusal_result(
        self,
        config,
        field,
        *,
        config_refusal=True,
        stdout="",
        stderr=None,
        extra_records=(),
        xtask_log="2026-12-14T15:51:25+00:00 INFO  [yard_log::diagnostic_log] xtask 0.1.0 (dev.yard.xtask) starting\n",
    ):
        if stderr is None:
            if config_refusal:
                stderr = f"config: product config {config}: `{field}` is invalid\n"
            else:
                stderr = (
                    f"config: `{field}` must be a desktop-application component with an id "
                    "matching the product identifier\n"
                )
        records = [
            {"kind": "run-start", "t": 1, "name": "xtask", "version": "0.1.0", "os": "linux"},
            {"kind": "group-start", "t": 2, "id": 1, "parent": None, "name": "bundle-linux",
             "fields": {"config": str(config), "dev": False}},
            {"kind": "line", "t": 3, "group": 1, "level": "DEBUG", "target": "xtask::dev::bundle",
             "message": "package", "fields": {"package": "yard", "binary": "yard", "config": str(config)}},
            {"kind": "group-start", "t": 4, "id": 2, "parent": 1, "name": "build-config-read",
             "fields": {"file": str(config)}},
        ]
        if config_refusal:
            records.append(
                {"kind": "line", "t": 5, "group": 2, "level": "INFO", "target": "yard_build_config::config",
                 "message": f"refused: invalid product config field `{field}`", "fields": {}}
            )
        else:
            records.append(
                {"kind": "line", "t": 5, "group": 2, "level": "DEBUG", "target": "yard_build_config::config",
                 "message": "linux metadata", "fields": {"categories": 1, "comment": True, "metainfo": True}}
            )
        records.extend([
            {"kind": "group-end", "t": 6, "id": 2, "outcome": "success"},
            {"kind": "line", "t": 7, "group": 1, "level": "INFO", "target": "xtask::dev::bundle::linux",
             "message": "refused: invalid Linux bundle input", "fields": {"step": "config"}},
            *extra_records,
            {"kind": "group-end", "t": 8, "id": 1, "outcome": "success"},
            {"kind": "run-end", "t": 9},
        ])
        return {
            "returncode": 1,
            "stdout": stdout,
            "stderr": stderr,
            "lifecycle": jsonl(records),
            "xtask_log": xtask_log,
        }

    def test_prepare_config_copies_icon_writes_metainfo_and_keeps_source_untouched(self):
        source = self.make_fake_source(icon_rel="assets/yard-icon.png")
        original = (source / "app/yard/product.toml").read_text(encoding="utf-8")
        cfg, text, icon, meta = checks.prepare_config(
            source,
            self.root / "tmp-cfg",
            '[release.linux]\ncategories = ["Utility", "Office"]\n',
            metainfo_rel=checks.PLANTED_META_REL,
            metainfo_xml=checks.render_metainfo_template("vn.risotech.yard"),
        )
        self.assertTrue(cfg.is_file())
        self.assertTrue(icon.is_file())
        self.assertIsNotNone(meta)
        self.assertTrue(meta.is_file())
        self.assertIn(f'icon = "{checks.PLANTED_ICON_NAME}"', text)
        self.assertIn('categories = ["Utility", "Office"]', text)
        self.assertEqual((source / "app/yard/product.toml").read_text(encoding="utf-8"), original)

    def test_parse_desktop_entry_rejects_malformed_and_duplicates(self):
        parsed = checks.parse_desktop_entry("[Desktop Entry]\nName=yard\nStartupWMClass=vn.risotech.yard\n")
        self.assertEqual(parsed, {"Name": "yard", "StartupWMClass": "vn.risotech.yard"})
        for bad in (
            "[Desktop Entry]\nName=yard",
            "Name=yard\n",
            "[Desktop Entry]\n\nName=yard\n",
            "[Desktop Entry]\nNotAKeyValue\n",
            "[Desktop Entry]\nName=a\nName=b\n",
        ):
            with self.subTest(bad=bad), self.assertRaises(AssertionError):
                checks.parse_desktop_entry(bad)

    def test_verify_metainfo_xml_accepts_valid_and_rejects_corruptions(self):
        checks.verify_metainfo_xml(
            rendered_metainfo(extra_xml='  <name xml:lang="fr">Yard FR</name>\n'),
            expected_id="vn.risotech.yard",
            expected_name="yard",
            expected_version="0.1.0",
        )
        bad_cases = [
            ("wrong-id", rendered_metainfo(identifier="org.other.app")),
            ("placeholder-name", rendered_metainfo(name=checks.PLACEHOLDER_APP_NAME)),
            ("placeholder-launchable", rendered_metainfo(launchable=checks.PLACEHOLDER_LAUNCHABLE)),
            ("wrong-version", rendered_metainfo(version="0.0.1")),
            ("missing-date", rendered_metainfo(date=None)),
            ("clobbered-dev-name", rendered_metainfo(dev_name="yard")),
            ("missing-summary", rendered_metainfo(summary="wrong summary")),
            ("malformed-xml", "<component><unclosed>"),
        ]
        for label, xml in bad_cases:
            with self.subTest(label=label), self.assertRaises(AssertionError):
                checks.verify_metainfo_xml(
                    xml,
                    expected_id="vn.risotech.yard",
                    expected_name="yard",
                    expected_version="0.1.0",
                )

    def test_verify_bundle_run_full_metadata_happy_and_determinism(self):
        source = self.make_fake_source()
        product = checks.read_product_toml(source / "app/yard/product.toml")
        cfg = (self.root / "cfg/product.toml").resolve()
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("", encoding="utf-8")

        calls = []

        def fake_validator(tool, args):
            calls.append((tool, tuple(args)))
            return 0, "Validation was successful: pedantic: 0\n", ""

        runs = []
        for idx in (1, 2):
            out_dir = self.root / f"out-{idx}"
            unpack_dir = self.root / f"unpack-{idx}"
            archive, digest = self.make_linux_bundle(out_dir, with_metadata=True)
            result = self.valid_bundle_result(cfg, archive, digest, with_metadata=True)
            evidence, desktop_b, meta_b, install_b = checks.verify_bundle_run(
                result,
                arch="x86_64",
                product=product,
                config=cfg,
                out_dir=out_dir,
                unpack_dir=unpack_dir,
                icon_width=1024,
                expect_metadata=True,
                allowed_config_paths=(str(cfg),),
                disallowed_markers=(str(self.root), out_dir.name, checks.PLANTED_ICON_NAME, checks.PLANTED_META_FILE),
                planted_content_markers=(checks.PLANTED_COMMENT, checks.PLANTED_COMMENT_TOKEN, "<component"),
                validator_runner=fake_validator,
            )
            self.assertTrue(any("desktop-file-validate exited 0" in line for line in evidence))
            self.assertTrue(any("appstreamcli validate --no-net exited 0" in line for line in evidence))
            runs.append((desktop_b, meta_b, install_b))

        self.assertEqual([tool for tool, _ in calls], [
            "desktop-file-validate", "appstreamcli", "desktop-file-validate", "appstreamcli",
        ])
        self.assertIn("byte-identical", checks.verify_determinism(runs[0], runs[1]))

        # Determinism fails if any of the three outputs diverges.
        for idx in (0, 1, 2):
            mutated = list(runs[1])
            mutated[idx] = mutated[idx] + b"x"
            with self.subTest(diff_index=idx), self.assertRaises(AssertionError):
                checks.verify_determinism(runs[0], tuple(mutated))

    def test_verify_bundle_run_rejects_validator_failures_leaks_and_wrong_metadata(self):
        source = self.make_fake_source()
        product = checks.read_product_toml(source / "app/yard/product.toml")
        cfg = (self.root / "cfg/product.toml").resolve()
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("", encoding="utf-8")

        def ok_validator(_tool, _args):
            return 0, "OK\n", ""

        # Validator failures.
        for failing_tool in ("desktop-file-validate", "appstreamcli"):
            with self.subTest(failing_tool=failing_tool):
                out_dir = self.root / f"out-{failing_tool}"
                archive, digest = self.make_linux_bundle(out_dir, with_metadata=True)
                res = self.valid_bundle_result(cfg, archive, digest, with_metadata=True)

                def runner(tool, _args, bad=failing_tool):
                    return (1, "", "validation error") if tool == bad else (0, "OK\n", "")

                with self.assertRaisesRegex(AssertionError, failing_tool):
                    checks.verify_bundle_run(
                        res,
                        arch="x86_64",
                        product=product,
                        config=cfg,
                        out_dir=out_dir,
                        unpack_dir=self.root / f"unpack-{failing_tool}",
                        icon_width=1024,
                        expect_metadata=True,
                        allowed_config_paths=(str(cfg),),
                        disallowed_markers=(str(self.root),),
                        planted_content_markers=(checks.PLANTED_COMMENT_TOKEN,),
                        validator_runner=runner,
                    )

        # Trace path leak, planted comment leak, wrong counts, and WARN/ERROR.
        scenarios = [
            (
                "extra-path-in-trace",
                {"extra_records": (
                    {"kind": "line", "t": 10, "group": 1, "level": "DEBUG", "target": "xtask",
                     "message": "publish", "fields": {"destination": f"{self.root}/out-leak/yard.app"}},
                )},
            ),
            (
                "metainfo-filename-in-trace",
                {"extra_records": (
                    {"kind": "line", "t": 10, "group": 1, "level": "DEBUG", "target": "xtask",
                     "message": "metainfo", "fields": {"file": checks.PLANTED_META_FILE}},
                )},
            ),
            (
                "planted-comment-in-trace",
                {"extra_records": (
                    {"kind": "line", "t": 10, "group": 1, "level": "DEBUG", "target": "xtask",
                     "message": checks.PLANTED_COMMENT_TOKEN, "fields": {}},
                )},
            ),
            (
                "planted-comment-in-xtask-log",
                {"xtask_log": f"2026-12-14T15:51:25Z INFO [xtask] {checks.PLANTED_COMMENT_TOKEN}\n"},
            ),
            (
                "wrong-metadata-count",
                {"metadata_fields": {"categories": 1, "comment": True, "metainfo": True}},
            ),
            (
                "warn-in-trace",
                {"extra_records": (
                    {"kind": "line", "t": 10, "group": 1, "level": "WARN", "target": "xtask",
                     "message": "unexpected warning", "fields": {}},
                )},
            ),
            (
                "error-in-xtask-log",
                {"xtask_log": "2026-12-14T15:51:25Z ERROR [xtask] failed\n"},
            ),
        ]
        for label, kwargs in scenarios:
            with self.subTest(label=label):
                out_dir = self.root / f"out-{label}"
                archive, digest = self.make_linux_bundle(out_dir, with_metadata=True)
                res = self.valid_bundle_result(cfg, archive, digest, with_metadata=True, **kwargs)
                with self.assertRaises(AssertionError):
                    checks.verify_bundle_run(
                        res,
                        arch="x86_64",
                        product=product,
                        config=cfg,
                        out_dir=out_dir,
                        unpack_dir=self.root / f"unpack-{label}",
                        icon_width=1024,
                        expect_metadata=True,
                        allowed_config_paths=(str(cfg),),
                        disallowed_markers=(str(self.root), out_dir.name, checks.PLANTED_META_FILE),
                        planted_content_markers=(checks.PLANTED_COMMENT_TOKEN,),
                        validator_runner=ok_validator,
                    )

        # Unescaped Comment in desktop entry must fail.
        out_bad_esc = self.root / "out-bad-esc"
        bad_desktop = (
            "[Desktop Entry]\nVersion=1.0\nType=Application\nName=yard\nExec=yard %U\n"
            "TryExec=yard\nIcon=vn.risotech.yard\nStartupNotify=true\n"
            "StartupWMClass=vn.risotech.yard\nMimeType=x-scheme-handler/yard;\n"
            f"Comment={checks.PLANTED_COMMENT}\nCategories=Utility;Office;\n"
        )
        archive, digest = self.make_linux_bundle(out_bad_esc, with_metadata=True, desktop_text=bad_desktop)
        res = self.valid_bundle_result(cfg, archive, digest, with_metadata=True)
        with self.assertRaisesRegex(AssertionError, "Desktop entry fields mismatch"):
            checks.verify_bundle_run(
                res,
                arch="x86_64",
                product=product,
                config=cfg,
                out_dir=out_bad_esc,
                unpack_dir=self.root / "unpack-bad-esc",
                icon_width=1024,
                expect_metadata=True,
                allowed_config_paths=(str(cfg),),
                disallowed_markers=(str(self.root),),
                planted_content_markers=(checks.PLANTED_COMMENT_TOKEN,),
                validator_runner=ok_validator,
            )

    def test_verify_bundle_run_absent_metadata(self):
        source = self.make_fake_source()
        default_cfg = (source / "app/yard/product.toml").resolve()
        product = checks.read_product_toml(default_cfg)
        out_dir = self.root / "out-absent"
        archive, digest = self.make_linux_bundle(out_dir, with_metadata=False)
        res = self.valid_bundle_result(
            default_cfg,
            archive,
            digest,
            with_metadata=False,
            include_span_config=False,
        )

        called = []

        def fake_validator(tool, args):
            called.append(tool)
            return 0, "", ""

        evidence, _desktop, metainfo, _install = checks.verify_bundle_run(
            res,
            arch="x86_64",
            product=product,
            config=default_cfg,
            out_dir=out_dir,
            unpack_dir=self.root / "unpack-absent",
            icon_width=1024,
            expect_metadata=False,
            allowed_config_paths=(str(default_cfg),),
            disallowed_markers=(str(self.root / "out-absent"), "icon.png"),
            planted_content_markers=(),
            validator_runner=fake_validator,
        )
        self.assertIsNone(metainfo)
        self.assertEqual(called, ["desktop-file-validate"])
        self.assertTrue(any("no share/metainfo" in line for line in evidence))

        # Unexpected metainfo file when absent must fail.
        out_extra = self.root / "out-absent-extra"
        archive2, digest2 = self.make_linux_bundle(
            out_extra,
            with_metadata=False,
            extra_files={"share/metainfo/vn.risotech.yard.metainfo.xml": b"<component/>"},
        )
        res2 = self.valid_bundle_result(
            default_cfg, archive2, digest2, with_metadata=False, include_span_config=False,
        )
        with self.assertRaises(AssertionError):
            checks.verify_bundle_run(
                res2,
                arch="x86_64",
                product=product,
                config=default_cfg,
                out_dir=out_extra,
                unpack_dir=self.root / "unpack-absent-extra",
                icon_width=1024,
                expect_metadata=False,
                allowed_config_paths=(str(default_cfg),),
                disallowed_markers=(),
                planted_content_markers=(),
                validator_runner=fake_validator,
            )

    def test_verify_refusal_all_five_fixtures_and_failure_modes(self):
        self.assertEqual(
            [f.label for f in checks.REFUSAL_FIXTURES],
            [
                "audio-without-audiovideo",
                "unregistered-category",
                "no-main-category",
                "mismatched-metainfo-id",
                "missing-metainfo-path",
            ],
        )
        for fixture in checks.REFUSAL_FIXTURES:
            with self.subTest(fixture=fixture.label):
                cfg = (self.root / f"refuse-{fixture.label}/product.toml").resolve()
                cfg.parent.mkdir(parents=True, exist_ok=True)
                cfg.write_text("", encoding="utf-8")
                out_dir = self.root / f"out-{fixture.label}"
                res = self.refusal_result(
                    cfg,
                    fixture.expected_field,
                    config_refusal=fixture.expect_config_refusal,
                    extra_records=({"kind": "line", "t": 4510251015103, "group": 1,
                                    "level": "INFO", "target": "xtask",
                                    "message": "refused", "fields": {}},),
                )
                lines = checks.verify_refusal(
                    res,
                    config=cfg,
                    out_dir=out_dir,
                    expected_field=fixture.expected_field,
                    expect_config_refusal=fixture.expect_config_refusal,
                    allowed_config_paths=(str(cfg),),
                    disallowed_markers=(str(self.root), out_dir.name, *fixture.extra_path_markers),
                    planted_content_markers=fixture.planted_markers,
                )
                self.assertEqual(len(lines), 1)
                self.assertIn(f"`{fixture.expected_field}`", lines[0])
                for marker in fixture.planted_markers:
                    with self.subTest(marker=marker):
                        leaked = dict(res, stderr=res["stderr"] + marker + "\n")
                        with self.assertRaisesRegex(AssertionError, "leaked"):
                            checks.verify_refusal(
                                leaked,
                                config=cfg,
                                out_dir=out_dir,
                                expected_field=fixture.expected_field,
                                expect_config_refusal=fixture.expect_config_refusal,
                                allowed_config_paths=(str(cfg),),
                                disallowed_markers=(),
                                planted_content_markers=fixture.planted_markers,
                            )

        # Verify refusal catches violations.
        cfg = (self.root / "refuse-bad/product.toml").resolve()
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("", encoding="utf-8")
        out_missing = self.root / "out-never-created"

        def base():
            return self.refusal_result(cfg, "release.linux.categories", config_refusal=True)

        # Exit 0
        r = base()
        r["returncode"] = 0
        with self.assertRaises(AssertionError):
            checks.verify_refusal(
                r, config=cfg, out_dir=out_missing, expected_field="release.linux.categories",
                expect_config_refusal=True, allowed_config_paths=(str(cfg),),
                disallowed_markers=(), planted_content_markers=(),
            )
        # Compiled crate
        r = base()
        r["stderr"] += "   Compiling yard v0.1.0\n"
        with self.assertRaisesRegex(AssertionError, "compiled"):
            checks.verify_refusal(
                r, config=cfg, out_dir=out_missing, expected_field="release.linux.categories",
                expect_config_refusal=True, allowed_config_paths=(str(cfg),),
                disallowed_markers=(), planted_content_markers=(),
            )
        # Touched --out
        touched = self.root / "out-touched"
        touched.mkdir()
        with self.assertRaisesRegex(AssertionError, "created output folder"):
            checks.verify_refusal(
                base(), config=cfg, out_dir=touched, expected_field="release.linux.categories",
                expect_config_refusal=True, allowed_config_paths=(str(cfg),),
                disallowed_markers=(), planted_content_markers=(),
            )
        # Missing field name on stderr
        r = base()
        r["stderr"] = "config: something went wrong\n"
        with self.assertRaisesRegex(AssertionError, "stderr to name"):
            checks.verify_refusal(
                r, config=cfg, out_dir=out_missing, expected_field="release.linux.categories",
                expect_config_refusal=True, allowed_config_paths=(str(cfg),),
                disallowed_markers=(), planted_content_markers=(),
            )
        # ERROR in lifecycle
        r = self.refusal_result(
            cfg, "release.linux.categories", config_refusal=True,
            extra_records=({"kind": "line", "t": 8, "group": 1, "level": "ERROR", "target": "xtask",
                            "message": "failed", "fields": {}},),
        )
        with self.assertRaisesRegex(AssertionError, "ERROR"):
            checks.verify_refusal(
                r, config=cfg, out_dir=out_missing, expected_field="release.linux.categories",
                expect_config_refusal=True, allowed_config_paths=(str(cfg),),
                disallowed_markers=(), planted_content_markers=(),
            )
        # Planted comment leak in stderr
        r = base()
        r["stderr"] += "Planted refused audio comment planted-refused-audio-q7z4\n"
        with self.assertRaisesRegex(AssertionError, "leaked"):
            checks.verify_refusal(
                r, config=cfg, out_dir=out_missing, expected_field="release.linux.categories",
                expect_config_refusal=True, allowed_config_paths=(str(cfg),),
                disallowed_markers=(), planted_content_markers=checks.REFUSAL_FIXTURES[0].planted_markers,
            )

    def make_vendor_tar(self, path, *, compressed=False, files=None, include_symlink=False):
        mode = "w:gz" if compressed else "w:"
        entries = (
            {
                "alpha-0.1.0/Cargo.toml": b'[package]\nname = "alpha"\nversion = "0.1.0"\n',
                "alpha-0.1.0/src/lib.rs": b"pub fn alpha() -> u32 { 1 }\n",
            }
            if files is None
            else files
        )
        with tarfile.open(path, mode, format=tarfile.USTAR_FORMAT) as tar:
            for rel, data in sorted(entries.items()):
                info = tarfile.TarInfo(name=rel)
                info.size = len(data)
                info.mode = 0o644
                tar.addfile(info, io.BytesIO(data))
            if include_symlink:
                sym = tarfile.TarInfo(name="alpha-0.1.0/link")
                sym.type = tarfile.SYMTYPE
                sym.linkname = "Cargo.toml"
                tar.addfile(sym)
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def make_vendor_cargo_config_text(self, directory="vendor"):
        return (
            "[source.crates-io]\n"
            'replace-with = "vendored-sources"\n'
            "\n"
            "[source.vendored-sources]\n"
            f'directory = "{directory}"\n'
        )

    def make_flatpak_manifest_dict(
        self,
        *,
        source,
        commit=EXPECTED_COMMIT,
        config,
        icon_path,
        metainfo_path=None,
        license_path=None,
        expect_network=False,
        include_vendor=True,
        vendor_sha256=None,
        quoted_binary=True,
    ):
        finish_args = list(checks.FLATPAK_BASE_FINISH_ARGS)
        if expect_network:
            finish_args.append("--share=network")
        inline_lines = [
            'name = "yard"',
            'version = "0.1.0"',
            'identifier = "vn.risotech.yard"',
            'url_scheme = "yard"',
            'icon = "flatpak-icon.png"',
            f'update_url = "{checks.FLATPAK_UPDATE_URL}"',
            "",
            "[release.linux]",
            f"comment = {checks.toml_basic_string(checks.PLANTED_COMMENT)}",
            'categories = ["Utility", "Office"]',
        ]
        if metainfo_path is not None:
            inline_lines.append('metainfo = "flatpak-metainfo.xml"')
        if license_path is not None:
            inline_lines.append('license_file = "flatpak-license.txt"')
        if expect_network:
            inline_lines.append("network = true")
        sources = [
            {"type": "git", "url": f"file://{source}", "commit": commit},
            {"type": "dir", "path": "share", "dest": "share"},
            {
                "type": "inline",
                "dest-filename": "flatpak-build-product.toml",
                "contents": "\n".join(inline_lines) + "\n",
            },
            {"type": "file", "path": str(config), "dest-filename": "flatpak-product.toml"},
            {"type": "file", "path": str(icon_path), "dest-filename": "flatpak-icon.png"},
        ]
        if metainfo_path is not None:
            sources.append(
                {"type": "file", "path": str(metainfo_path), "dest-filename": "flatpak-metainfo.xml"}
            )
        if license_path is not None:
            sources.append(
                {"type": "file", "path": str(license_path), "dest-filename": "flatpak-license.txt"}
            )
        if include_vendor:
            sha = "a" * 64 if vendor_sha256 is None else vendor_sha256
            sources.append({
                "type": "archive",
                "path": checks.FLATPAK_VENDOR_ARCHIVE,
                "sha256": sha,
                "dest": "vendor",
                "strip-components": 0,
            })
            sources.append({
                "type": "file",
                "path": checks.FLATPAK_VENDOR_CONFIG,
                "dest": ".cargo",
                "dest-filename": "config.toml",
            })
        bin_token = "'yard'" if quoted_binary else "yard"
        return {
            "id": "vn.risotech.yard",
            "runtime": checks.FLATPAK_RUNTIME,
            "runtime-version": checks.FLATPAK_RUNTIME_VERSION,
            "sdk": checks.FLATPAK_SDK,
            "sdk-extensions": [checks.FLATPAK_RUST_EXTENSION],
            "command": "yard",
            "finish-args": finish_args,
            "build-options": {
                "append-path": checks.FLATPAK_APPEND_PATH,
                "env": {
                    "CARGO_HOME": checks.FLATPAK_CARGO_HOME,
                    "PRODUCT_CONFIG": checks.FLATPAK_PRODUCT_CONFIG_ENV,
                },
            },
            "modules": [{
                "name": "application",
                "buildsystem": "simple",
                "build-commands": [
                    "cp flatpak-build-product.toml flatpak-product.toml",
                    "cargo --offline build --release --locked --no-default-features --package yard --bin yard",
                    f"install -Dm755 target/release/{bin_token} /app/bin/yard",
                    "mkdir -p /app/share && cp -a share/. /app/share/",
                ],
                "sources": sources,
            }],
        }

    def make_flatpak_out(
        self,
        out_dir,
        manifest_dict,
        *,
        manifest_only=False,
        vendor_config_text=None,
        icon_sizes=(512,),
        with_metainfo=True,
        extra_share_files=None,
    ):
        out_dir.mkdir(parents=True, exist_ok=True)
        if not manifest_only:
            vendor_sha = self.make_vendor_tar(out_dir / checks.FLATPAK_VENDOR_ARCHIVE)
            for src in manifest_dict["modules"][0]["sources"]:
                if isinstance(src, dict) and src.get("type") == "archive":
                    src["sha256"] = vendor_sha
            cfg_text = (
                self.make_vendor_cargo_config_text()
                if vendor_config_text is None
                else vendor_config_text
            )
            (out_dir / checks.FLATPAK_VENDOR_CONFIG).write_text(cfg_text, encoding="utf-8")
        manifest_path = out_dir / "vn.risotech.yard.json"
        manifest_path.write_text(json.dumps(manifest_dict, indent=2) + "\n", encoding="utf-8")
        share = out_dir / "share"
        desktop_lines = [
            "[Desktop Entry]",
            "Version=1.0",
            "Type=Application",
            "Name=yard",
            "Exec=yard %U",
            "TryExec=yard",
            "Icon=vn.risotech.yard",
            "StartupNotify=true",
            "StartupWMClass=vn.risotech.yard",
            "MimeType=x-scheme-handler/yard;",
            f"Comment={checks.EXPECTED_ESCAPED_COMMENT}",
            f"Categories={checks.EXPECTED_CATEGORIES_VALUE}",
        ]
        files = {
            "applications/vn.risotech.yard.desktop": ("\n".join(desktop_lines) + "\n").encode("utf-8"),
        }
        for size in icon_sizes:
            files[f"icons/hicolor/{size}x{size}/apps/vn.risotech.yard.png"] = make_png(size)
        if with_metainfo:
            files["metainfo/vn.risotech.yard.metainfo.xml"] = rendered_metainfo().encode("utf-8")
        if extra_share_files:
            files.update(extra_share_files)
        for rel, data in files.items():
            path = share / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return manifest_path

    def valid_flatpak_gen_result(
        self,
        config,
        manifest_path,
        *,
        manifest_only=False,
        extra_records=(),
        xtask_log="2026-12-14T15:51:25+00:00 INFO  [yard_log::diagnostic_log] xtask 0.1.0 (dev.yard.xtask) starting\n",
        stderr="",
    ):
        steps = checks.FLATPAK_MANIFEST_ONLY_STEPS if manifest_only else checks.FLATPAK_STEPS
        records = [
            {"kind": "run-start", "t": 1, "name": "xtask", "version": "0.1.0", "os": "linux"},
            {"kind": "group-start", "t": 2, "id": 1, "parent": None, "name": "bundle-linux",
             "fields": {"config": str(config), "dev": False, "format": "flatpak"}},
            {"kind": "line", "t": 3, "group": 1, "level": "DEBUG", "target": "xtask::dev::bundle",
             "message": "package", "fields": {"package": "yard", "binary": "yard", "config": str(config)}},
            {"kind": "group-start", "t": 4, "id": 2, "parent": 1, "name": "build-config-read",
             "fields": {"file": str(config)}},
            {"kind": "line", "t": 5, "group": 2, "level": "DEBUG", "target": "yard_build_config::config",
             "message": "linux metadata", "fields": {"categories": 2, "comment": True, "metainfo": True}},
            {"kind": "group-end", "t": 6, "id": 2, "outcome": "success"},
        ]
        if not manifest_only:
            records.append(
                {"kind": "line", "t": 7, "group": 1, "level": "DEBUG",
                 "target": "xtask::dev::bundle::linux::flatpak",
                 "message": "dependency vendoring finished",
                 "fields": {"tool": "cargo vendor", "status": 0}}
            )
        records.extend([
            {"kind": "line", "t": 8, "group": 1, "level": "DEBUG",
             "target": "xtask::dev::bundle::linux::flatpak",
             "message": "published", "fields": {}},
            *extra_records,
            {"kind": "group-end", "t": 9, "id": 1, "outcome": "success"},
            {"kind": "run-end", "t": 10},
        ])
        stdout = "\n".join((*steps, str(manifest_path))) + "\n"
        return {
            "returncode": 0,
            "stdout": stdout,
            "stderr": stderr,
            "lifecycle": jsonl(records),
            "xtask_log": xtask_log,
        }

    def test_product_file_name_and_flatpak_paths(self):
        self.assertEqual(checks.product_file_name("yard"), "yard")
        self.assertEqual(checks.product_file_name("Lab Notes Pro"), "lab-notes-pro")
        self.assertEqual(checks.product_file_name("  My_App 2! "), "my-app-2")

        fake_home = self.root / "home"
        self.assertEqual(
            checks.flatpak_app_logs_dir("vn.risotech.yard", "yard", home=fake_home),
            fake_home / ".var/app/vn.risotech.yard/data/yard/logs",
        )
        non_tmp = self.root / "runner-temp"
        non_tmp.mkdir()
        self.assertEqual(
            checks.flatpak_work_base(self.root / "results", env={"RUNNER_TEMP": str(non_tmp)}),
            non_tmp.resolve(),
        )
        state = self.root / "cached-state"
        self.assertEqual(
            checks.flatpak_state_dir(self.root / "work", env={checks.FLATPAK_STATE_ENV: str(state)}),
            state.resolve(),
        )
        self.assertTrue(state.is_dir())

    def test_verify_git_clean_at_pin(self):
        def ok_runner(cmd, **_kw):
            if "rev-parse" in cmd:
                return 0, EXPECTED_COMMIT + "\n", ""
            return 0, "", ""

        self.assertEqual(checks.verify_git_clean_at_pin(self.root / "yard", runner=ok_runner), EXPECTED_COMMIT)

        def dirty_runner(cmd, **_kw):
            if "rev-parse" in cmd:
                return 0, EXPECTED_COMMIT + "\n", ""
            return 0, " M Cargo.lock\n", ""

        with self.assertRaisesRegex(AssertionError, "dirty"):
            checks.verify_git_clean_at_pin(self.root / "yard", runner=dirty_runner)

        def bad_sha_runner(_cmd, **_kw):
            return 0, "not-a-sha\n", ""

        with self.assertRaisesRegex(AssertionError, "40-char"):
            checks.verify_git_clean_at_pin(self.root / "yard", runner=bad_sha_runner)

    def test_verify_flatpak_manifest_and_finish_args(self):
        source = self.make_fake_source()
        product = checks.read_product_toml(source / "app/yard/product.toml")
        cfg, _txt, icon, meta = checks.prepare_config(
            source,
            self.root / "fp-cfg",
            checks._flatpak_extra_toml(include_network=False),
            metainfo_rel=checks.PLANTED_META_REL,
            metainfo_xml=checks.render_metainfo_template("vn.risotech.yard"),
        )
        for quoted in (True, False):
            doc = self.make_flatpak_manifest_dict(
                source=source, config=cfg, icon_path=icon, metainfo_path=meta,
                expect_network=False, quoted_binary=quoted,
            )
            checks.verify_flatpak_manifest(
                json.dumps(doc), product=product, source=source, commit=EXPECTED_COMMIT,
                config=cfg, icon_path=icon, metainfo_path=meta, expect_network=False,
            )

        doc_net = self.make_flatpak_manifest_dict(
            source=source, config=cfg, icon_path=icon, metainfo_path=meta, expect_network=True,
        )
        checks.verify_flatpak_manifest(
            json.dumps(doc_net), product=product, source=source, commit=EXPECTED_COMMIT,
            config=cfg, icon_path=icon, metainfo_path=meta, expect_network=True,
        )
        with self.assertRaisesRegex(AssertionError, "network"):
            checks.verify_flatpak_manifest(
                json.dumps(doc_net), product=product, source=source, commit=EXPECTED_COMMIT,
                config=cfg, icon_path=icon, metainfo_path=meta, expect_network=False,
            )

        for forbidden in (
            "--filesystem=home",
            "--filesystem=host",
            "--filesystem=xdg-documents",
            "--socket=session-bus",
            "--socket=system-bus",
            "--talk-name=org.freedesktop.Flatpak",
            "--own-name=vn.risotech.yard",
            "--socket=x11",
        ):
            with self.subTest(forbidden=forbidden):
                bad = self.make_flatpak_manifest_dict(
                    source=source, config=cfg, icon_path=icon, metainfo_path=meta,
                )
                bad["finish-args"].append(forbidden)
                with self.assertRaises(AssertionError):
                    checks.verify_flatpak_manifest(
                        json.dumps(bad), product=product, source=source, commit=EXPECTED_COMMIT,
                        config=cfg, icon_path=icon, metainfo_path=meta,
                    )

        # Reject wrong runtime, missing PRODUCT_CONFIG, build network, git branch,
        # legacy cargo-sources.json, missing/wrong vendor archive or cargo-config.toml, missing file source.
        mutations = [
            ("wrong-runtime-version", lambda d: d.__setitem__("runtime-version", "25.08")),
            ("wrong-sdk-ext", lambda d: d.__setitem__("sdk-extensions", [])),
            ("missing-product-config", lambda d: d["build-options"]["env"].pop("PRODUCT_CONFIG")),
            ("build-network", lambda d: d["build-options"].__setitem__("build-args", ["--share=network"])),
            ("git-branch", lambda d: d["modules"][0]["sources"][0].__setitem__("branch", "main")),
            ("legacy-cargo-sources", lambda d: d["modules"][0]["sources"].append("cargo-sources.json")),
            ("missing-vendor-archive", lambda d: d["modules"][0]["sources"].pop(6)),
            ("bad-vendor-sha256", lambda d: d["modules"][0]["sources"][6].__setitem__("sha256", "not-hex")),
            ("missing-cargo-config", lambda d: d["modules"][0]["sources"].pop(7)),
            ("missing-icon-file-source", lambda d: d["modules"][0]["sources"].pop(4)),
        ]
        for label, mutate in mutations:
            with self.subTest(mutation=label):
                bad = self.make_flatpak_manifest_dict(
                    source=source, config=cfg, icon_path=icon, metainfo_path=meta,
                )
                mutate(bad)
                with self.assertRaises(AssertionError):
                    checks.verify_flatpak_manifest(
                        json.dumps(bad), product=product, source=source, commit=EXPECTED_COMMIT,
                        config=cfg, icon_path=icon, metainfo_path=meta,
                        expect_vendor_sources=True,
                    )

        # Reject vendor archive sha256 mismatch against actual archive digest.
        good_doc = self.make_flatpak_manifest_dict(
            source=source, config=cfg, icon_path=icon, metainfo_path=meta,
            vendor_sha256="a" * 64,
        )
        with self.assertRaisesRegex(AssertionError, "sha256 mismatch"):
            checks.verify_flatpak_manifest(
                json.dumps(good_doc), product=product, source=source, commit=EXPECTED_COMMIT,
                config=cfg, icon_path=icon, metainfo_path=meta,
                expect_vendor_sources=True, expected_vendor_sha256="b" * 64,
            )

        # Manifest-only mode must omit vendor archive and cargo-config.toml.
        mo_doc = self.make_flatpak_manifest_dict(
            source=source, config=cfg, icon_path=icon, metainfo_path=meta, include_vendor=False,
        )
        checks.verify_flatpak_manifest(
            json.dumps(mo_doc), product=product, source=source, commit=EXPECTED_COMMIT,
            config=cfg, icon_path=icon, metainfo_path=meta, expect_vendor_sources=False,
        )
        with self.assertRaisesRegex(AssertionError, "omit vendor archive"):
            checks.verify_flatpak_manifest(
                json.dumps(good_doc), product=product, source=source, commit=EXPECTED_COMMIT,
                config=cfg, icon_path=icon, metainfo_path=meta, expect_vendor_sources=False,
            )

        # Reject unexpected flatpak-license.txt or other extra sources when config has no license_file.
        extra_lic = self.root / "unexpected-license.txt"
        extra_lic.write_text("MIT\n", encoding="utf-8")
        unexpected_source_cases = [
            (
                "unexpected-license-source-without-config-license",
                self.make_flatpak_manifest_dict(
                    source=source, config=cfg, icon_path=icon, metainfo_path=meta,
                    license_path=extra_lic, include_vendor=False,
                ),
            ),
            (
                "unexpected-extra-file-source",
                (lambda d: (
                    d["modules"][0]["sources"].append(
                        {"type": "file", "path": str(extra_lic), "dest-filename": "flatpak-extra.txt"}
                    ),
                    d,
                )[1])(
                    self.make_flatpak_manifest_dict(
                        source=source, config=cfg, icon_path=icon, metainfo_path=meta, include_vendor=False,
                    )
                ),
            ),
            (
                "unexpected-inline-source",
                (lambda d: (
                    d["modules"][0]["sources"].append(
                        {"type": "inline", "dest-filename": "extra.txt", "contents": "x"}
                    ),
                    d,
                )[1])(
                    self.make_flatpak_manifest_dict(
                        source=source, config=cfg, icon_path=icon, metainfo_path=meta, include_vendor=False,
                    )
                ),
            ),
            (
                "unexpected-script-source",
                (lambda d: (
                    d["modules"][0]["sources"].append({"type": "script", "commands": ["true"]}),
                    d,
                )[1])(
                    self.make_flatpak_manifest_dict(
                        source=source, config=cfg, icon_path=icon, metainfo_path=meta, include_vendor=False,
                    )
                ),
            ),
        ]
        for label, bad_doc in unexpected_source_cases:
            with self.subTest(unexpected=label), self.assertRaises(AssertionError):
                checks.verify_flatpak_manifest(
                    json.dumps(bad_doc), product=product, source=source, commit=EXPECTED_COMMIT,
                    config=cfg, icon_path=icon, metainfo_path=meta, expect_vendor_sources=False,
                )

    def test_verify_flatpak_manifest_license_file_source_and_bytes(self):
        source = self.make_fake_fixture_source()
        fixture = checks.fixture_paths(source)
        product = fixture["product"]
        lic_bytes = fixture["license_abs"].read_bytes()

        # Happy path with explicit license_path and with auto-detection from config.
        doc = self.make_flatpak_manifest_dict(
            source=source,
            config=fixture["config_abs"],
            icon_path=fixture["icon_abs"],
            metainfo_path=fixture["metainfo_abs"],
            license_path=fixture["license_abs"],
            include_vendor=True,
        )
        checks.verify_flatpak_manifest(
            json.dumps(doc),
            product=product,
            source=source,
            commit=EXPECTED_COMMIT,
            config=fixture["config_abs"],
            icon_path=fixture["icon_abs"],
            metainfo_path=fixture["metainfo_abs"],
            license_path=fixture["license_abs"],
            expected_license_bytes=lic_bytes,
            expect_vendor_sources=True,
        )
        # Auto-detects release.linux.license_file from config when license_path is omitted.
        checks.verify_flatpak_manifest(
            json.dumps(doc),
            product=product,
            source=source,
            commit=EXPECTED_COMMIT,
            config=fixture["config_abs"],
            icon_path=fixture["icon_abs"],
            metainfo_path=fixture["metainfo_abs"],
            expect_vendor_sources=True,
        )

        # Reject missing flatpak-license.txt when config has license_file.
        doc_no_lic = self.make_flatpak_manifest_dict(
            source=source,
            config=fixture["config_abs"],
            icon_path=fixture["icon_abs"],
            metainfo_path=fixture["metainfo_abs"],
            license_path=None,
            include_vendor=True,
        )
        with self.assertRaisesRegex(AssertionError, "license_file"):
            checks.verify_flatpak_manifest(
                json.dumps(doc_no_lic),
                product=product,
                source=source,
                commit=EXPECTED_COMMIT,
                config=fixture["config_abs"],
                icon_path=fixture["icon_abs"],
                metainfo_path=fixture["metainfo_abs"],
                license_path=fixture["license_abs"],
                expect_vendor_sources=True,
            )

        # Reject inline config missing flatpak-license.txt rewrite even if file source exists.
        bad_inline = json.loads(json.dumps(doc))
        bad_inline["modules"][0]["sources"][2]["contents"] = bad_inline["modules"][0]["sources"][2][
            "contents"
        ].replace('license_file = "flatpak-license.txt"', 'license_file = "../../LICENSE"')
        with self.assertRaisesRegex(AssertionError, "license_file mismatch"):
            checks.verify_flatpak_manifest(
                json.dumps(bad_inline),
                product=product,
                source=source,
                commit=EXPECTED_COMMIT,
                config=fixture["config_abs"],
                icon_path=fixture["icon_abs"],
                metainfo_path=fixture["metainfo_abs"],
                license_path=fixture["license_abs"],
                expect_vendor_sources=True,
            )

        # Reject flatpak-license.txt pointing at the wrong file path.
        other_lic = self.root / "other-LICENSE"
        other_lic.write_bytes(lic_bytes)
        bad_path = self.make_flatpak_manifest_dict(
            source=source,
            config=fixture["config_abs"],
            icon_path=fixture["icon_abs"],
            metainfo_path=fixture["metainfo_abs"],
            license_path=other_lic,
            include_vendor=True,
        )
        with self.assertRaisesRegex(AssertionError, "flatpak-license.txt.*path mismatch"):
            checks.verify_flatpak_manifest(
                json.dumps(bad_path),
                product=product,
                source=source,
                commit=EXPECTED_COMMIT,
                config=fixture["config_abs"],
                icon_path=fixture["icon_abs"],
                metainfo_path=fixture["metainfo_abs"],
                license_path=fixture["license_abs"],
                expect_vendor_sources=True,
            )

        # Reject flatpak-license.txt whose bytes differ from expected licence bytes.
        with self.assertRaisesRegex(AssertionError, "flatpak-license.txt bytes mismatch"):
            checks.verify_flatpak_manifest(
                json.dumps(doc),
                product=product,
                source=source,
                commit=EXPECTED_COMMIT,
                config=fixture["config_abs"],
                icon_path=fixture["icon_abs"],
                metainfo_path=fixture["metainfo_abs"],
                license_path=fixture["license_abs"],
                expected_license_bytes=b"DIFFERENT LICENSE BYTES\n",
                expect_vendor_sources=True,
            )

        # Still refuse any unexpected extra file source alongside flatpak-license.txt.
        extra_src = json.loads(json.dumps(doc))
        extra_src["modules"][0]["sources"].append(
            {"type": "file", "path": str(fixture["license_abs"]), "dest-filename": "flatpak-stray.txt"}
        )
        with self.assertRaisesRegex(AssertionError, "Manifest file sources mismatch"):
            checks.verify_flatpak_manifest(
                json.dumps(extra_src),
                product=product,
                source=source,
                commit=EXPECTED_COMMIT,
                config=fixture["config_abs"],
                icon_path=fixture["icon_abs"],
                metainfo_path=fixture["metainfo_abs"],
                license_path=fixture["license_abs"],
                expect_vendor_sources=True,
            )

    def test_verify_vendor_archive_and_cargo_config(self):
        good_tar = self.root / "vendor-good.tar"
        expected_sha = self.make_vendor_tar(good_tar)
        sha, files, _dirs, _size = checks.verify_vendor_archive(good_tar)
        self.assertEqual(sha, expected_sha)
        self.assertEqual(files, 2)

        gz_tar = self.root / "vendor.tar.gz"
        self.make_vendor_tar(gz_tar, compressed=True)
        with self.assertRaisesRegex(AssertionError, "uncompressed POSIX ustar"):
            checks.verify_vendor_archive(gz_tar)

        sym_tar = self.root / "vendor-sym.tar"
        self.make_vendor_tar(sym_tar, include_symlink=True)
        with self.assertRaisesRegex(AssertionError, "non-regular member"):
            checks.verify_vendor_archive(sym_tar)

        cfg_path = self.root / "cargo-config.toml"
        cfg_path.write_text(self.make_vendor_cargo_config_text(), encoding="utf-8")
        count, _text = checks.verify_vendor_cargo_config(cfg_path)
        self.assertEqual(count, 2)

        cfg_path.write_text("[source.vendored-sources]\ndirectory = \"other\"\n", encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "directory='vendor'"):
            checks.verify_vendor_cargo_config(cfg_path)

    def test_verify_flatpak_generation_happy_and_failure_modes(self):
        source = self.make_fake_source()
        product = checks.read_product_toml(source / "app/yard/product.toml")
        cfg, _txt, icon, meta = checks.prepare_config(
            source,
            self.root / "fp-gen-cfg",
            checks._flatpak_extra_toml(include_network=False),
            metainfo_rel=checks.PLANTED_META_REL,
            metainfo_xml=checks.render_metainfo_template("vn.risotech.yard"),
        )
        out_dir = self.root / "fp-out"
        manifest_dict = self.make_flatpak_manifest_dict(
            source=source, config=cfg, icon_path=icon, metainfo_path=meta, include_vendor=True,
        )
        manifest_path = self.make_flatpak_out(out_dir, manifest_dict, manifest_only=False)
        res = self.valid_flatpak_gen_result(cfg, manifest_path, manifest_only=False)

        called = []

        def ok_validator(tool, args):
            called.append(tool)
            return 0, "OK\n", ""

        evidence, got_path, _text, meta_bytes = checks.verify_flatpak_generation(
            res,
            product=product,
            source=source,
            commit=EXPECTED_COMMIT,
            config=cfg,
            icon_path=icon,
            metainfo_path=meta,
            icon_width=1024,
            out_dir=out_dir,
            allowed_config_paths=(str(cfg),),
            disallowed_markers=(str(self.root), out_dir.name, icon.name, checks.PLANTED_META_FILE),
            planted_content_markers=checks._flatpak_planted_content(),
            manifest_only=False,
            expect_network=False,
            validator_runner=ok_validator,
        )
        self.assertEqual(got_path, manifest_path)
        self.assertIsNotNone(meta_bytes)
        self.assertEqual(called, ["desktop-file-validate", "appstreamcli"])
        self.assertTrue(any("vendor.tar=2 files" in line for line in evidence))
        self.assertTrue(any("512x512 px" in line for line in evidence))

        # Reject 1024x1024 icon staged in Flatpak output.
        out_1024 = self.root / "fp-out-1024"
        dict_1024 = self.make_flatpak_manifest_dict(
            source=source, config=cfg, icon_path=icon, metainfo_path=meta, include_vendor=False,
        )
        path_1024 = self.make_flatpak_out(
            out_1024, dict_1024, manifest_only=True, icon_sizes=(512, 1024),
        )
        res_1024 = self.valid_flatpak_gen_result(cfg, path_1024, manifest_only=True)
        with self.assertRaisesRegex(AssertionError, "oversized icon.*1024x1024"):
            checks.verify_flatpak_generation(
                res_1024,
                product=product, source=source, commit=EXPECTED_COMMIT, config=cfg,
                icon_path=icon, metainfo_path=meta, icon_width=1024, out_dir=out_1024,
                allowed_config_paths=(str(cfg),), disallowed_markers=(),
                planted_content_markers=(), manifest_only=True, validator_runner=ok_validator,
            )

        # Reject oversized icon trace event in Flatpak bundle-linux lifecycle.
        out_trace_1024 = self.root / "fp-out-trace-1024"
        dict_trace = self.make_flatpak_manifest_dict(
            source=source, config=cfg, icon_path=icon, metainfo_path=meta, include_vendor=False,
        )
        path_trace = self.make_flatpak_out(out_trace_1024, dict_trace, manifest_only=True)
        res_trace_1024 = self.valid_flatpak_gen_result(
            cfg,
            path_trace,
            manifest_only=True,
            extra_records=(
                {"kind": "line", "t": 7, "group": 1, "level": "DEBUG",
                 "target": "xtask::dev::bundle::linux", "message": "icon", "fields": {"size": 1024}},
            ),
        )
        with self.assertRaisesRegex(AssertionError, "larger than 512px"):
            checks.verify_flatpak_generation(
                res_trace_1024,
                product=product, source=source, commit=EXPECTED_COMMIT, config=cfg,
                icon_path=icon, metainfo_path=meta, icon_width=1024, out_dir=out_trace_1024,
                allowed_config_paths=(str(cfg),), disallowed_markers=(),
                planted_content_markers=(), manifest_only=True, validator_runner=ok_validator,
            )

        # Smaller icons alongside 512x512 are accepted as long as no icon exceeds 512x512.
        out_256_512 = self.root / "fp-out-256-512"
        dict_256 = self.make_flatpak_manifest_dict(
            source=source, config=cfg, icon_path=icon, metainfo_path=meta, include_vendor=False,
        )
        path_256 = self.make_flatpak_out(
            out_256_512, dict_256, manifest_only=True, icon_sizes=(256, 512),
        )
        res_256 = self.valid_flatpak_gen_result(cfg, path_256, manifest_only=True)
        ev_256, _, _, _ = checks.verify_flatpak_generation(
            res_256,
            product=product, source=source, commit=EXPECTED_COMMIT, config=cfg,
            icon_path=icon, metainfo_path=meta, icon_width=1024, out_dir=out_256_512,
            allowed_config_paths=(str(cfg),), disallowed_markers=(),
            planted_content_markers=(), manifest_only=True, validator_runner=ok_validator,
        )
        self.assertTrue(any("256x256 px" in line and "512x512 px" in line for line in ev_256))

        # Tampering with vendor.tar after manifest creation must fail SHA-256 check.
        self.make_vendor_tar(
            out_dir / checks.FLATPAK_VENDOR_ARCHIVE,
            files={"alpha-0.1.0/Cargo.toml": b"[package]\nname = \"changed\"\n"},
        )
        with self.assertRaisesRegex(AssertionError, "sha256 mismatch"):
            checks.verify_flatpak_generation(
                res,
                product=product, source=source, commit=EXPECTED_COMMIT, config=cfg,
                icon_path=icon, metainfo_path=meta, icon_width=1024, out_dir=out_dir,
                allowed_config_paths=(str(cfg),), disallowed_markers=(),
                planted_content_markers=(), validator_runner=ok_validator,
            )

        # Legacy cargo-sources.json in output must fail.
        (out_dir / "cargo-sources.json").write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "cargo-sources.json"):
            checks.verify_flatpak_generation(
                res,
                product=product, source=source, commit=EXPECTED_COMMIT, config=cfg,
                icon_path=icon, metainfo_path=meta, icon_width=1024, out_dir=out_dir,
                allowed_config_paths=(str(cfg),), disallowed_markers=(),
                planted_content_markers=(), validator_runner=ok_validator,
            )

        # --manifest-only with network = true.
        out_net = self.root / "fp-out-net"
        net_dict = self.make_flatpak_manifest_dict(
            source=source, config=cfg, icon_path=icon, metainfo_path=meta,
            expect_network=True, include_vendor=False,
        )
        net_path = self.make_flatpak_out(out_net, net_dict, manifest_only=True)
        net_res = self.valid_flatpak_gen_result(cfg, net_path, manifest_only=True)
        checks.verify_flatpak_generation(
            net_res,
            product=product, source=source, commit=EXPECTED_COMMIT, config=cfg,
            icon_path=icon, metainfo_path=meta, icon_width=1024, out_dir=out_net,
            allowed_config_paths=(str(cfg),), disallowed_markers=(),
            planted_content_markers=checks._flatpak_planted_content(),
            manifest_only=True, expect_network=True, validator_runner=ok_validator,
        )

    def test_verify_flatpak_builder_lint_classifies_expected_and_rejects_unexpected(self):
        manifest = self.root / "vn.risotech.yard.json"

        # Clean exit 0 with empty stdout.
        lines, payload = checks.verify_flatpak_builder_lint(
            manifest, self.root, runner=lambda _m, _w: (0, "", "", ["flatpak-builder-lint"]),
        )
        self.assertEqual(payload["errors"], [])
        self.assertIn("unexpected errors=0", lines[0])

        # Expected non-Flathub findings only.
        lint_json = json.dumps({
            "errors": [
                "module-application-source-git-url-not-http",
                "appid-url-not-reachable",
            ],
            "info": ["appid-url-not-reachable: Tried https://risotech.vn"],
        })
        lines, payload = checks.verify_flatpak_builder_lint(
            manifest, self.root, runner=lambda _m, _w: (1, lint_json, "", ["flatpak", "run"]),
        )
        self.assertEqual(payload["unexpected_errors"], [])
        self.assertEqual(sorted(payload["expected_non_flathub_errors"]), [
            "appid-url-not-reachable", "module-application-source-git-url-not-http",
        ])
        self.assertTrue(any("expected non-Flathub finding: module-application-source-git-url-not-http" in l for l in lines))

        # Unexpected error must fail.
        bad_err = json.dumps({
            "errors": ["module-application-source-git-url-not-http", "finish-args-contains-both-x11-and-wayland"],
        })
        with self.assertRaisesRegex(AssertionError, "finish-args-contains-both-x11-and-wayland"):
            checks.verify_flatpak_builder_lint(
                manifest, self.root, runner=lambda _m, _w: (1, bad_err, "", ["lint"]),
            )

        # Warning must fail.
        bad_warn = json.dumps({"warnings": ["finish-args-only-wayland"]})
        with self.assertRaisesRegex(AssertionError, "unexpected warning"):
            checks.verify_flatpak_builder_lint(
                manifest, self.root, runner=lambda _m, _w: (0, bad_warn, "", ["lint"]),
            )

        # Crash (exit != 0, empty stdout) must fail.
        with self.assertRaisesRegex(AssertionError, "empty JSON output"):
            checks.verify_flatpak_builder_lint(
                manifest, self.root, runner=lambda _m, _w: (127, "", "not found", ["lint"]),
            )

        # Non-JSON output must fail.
        with self.assertRaisesRegex(AssertionError, "non-JSON"):
            checks.verify_flatpak_builder_lint(
                manifest, self.root, runner=lambda _m, _w: (1, "Traceback...", "", ["lint"]),
            )

    def test_verify_flatpak_permissions(self):
        valid_no_net = "[Context]\nshared=ipc;\nsockets=wayland;fallback-x11;\ndevices=dri;\n"
        summary = checks.verify_flatpak_permissions(valid_no_net, expect_network=False)
        self.assertIn("shared=['ipc']", summary)
        self.assertIn("matches manifest exactly", summary)

        # Flatpak <=1.16 writes sockets=x11;wayland;fallback-x11; for pre-0.11.3 backcompat.
        valid_backcompat_x11 = "[Context]\nshared=ipc;\nsockets=x11;wayland;fallback-x11;\ndevices=dri;\n"
        bc_summary = checks.verify_flatpak_permissions(valid_backcompat_x11, expect_network=False)
        self.assertIn("sockets=['fallback-x11', 'wayland', 'x11']", bc_summary)
        self.assertIn("option_socket_cb", bc_summary)
        self.assertIn("Wayland sessions get no X11 socket", bc_summary)

        valid_net = "[Context]\nshared=ipc;network;\nsockets=wayland;fallback-x11;\ndevices=dri;\n"
        checks.verify_flatpak_permissions(valid_net, expect_network=True)
        with self.assertRaisesRegex(AssertionError, "shared mismatch"):
            checks.verify_flatpak_permissions(valid_net, expect_network=False)

        valid_net_bc = "[Context]\nshared=ipc;network;\nsockets=x11;wayland;fallback-x11;\ndevices=dri;\n"
        checks.verify_flatpak_permissions(valid_net_bc, expect_network=True)
        with self.assertRaisesRegex(AssertionError, "shared mismatch"):
            checks.verify_flatpak_permissions(valid_net_bc, expect_network=False)

        bad_cases = [
            ("missing-context", "[Environment]\nFOO=1\n"),
            ("filesystem-home", valid_no_net + "filesystems=home;\n"),
            ("filesystem-host", valid_no_net + "filesystems=host;\n"),
            ("filesystem-home-with-backcompat-x11", valid_backcompat_x11 + "filesystems=home;\n"),
            ("filesystem-host-with-backcompat-x11", valid_backcompat_x11 + "filesystems=host;\n"),
            ("socket-x11-alone", "[Context]\nshared=ipc;\nsockets=x11;\ndevices=dri;\n"),
            ("socket-wayland-x11-without-fallback", "[Context]\nshared=ipc;\nsockets=wayland;x11;\ndevices=dri;\n"),
            ("socket-fallback-x11-without-wayland", "[Context]\nshared=ipc;\nsockets=fallback-x11;x11;\ndevices=dri;\n"),
            ("socket-pulseaudio-with-backcompat-x11", "[Context]\nshared=ipc;\nsockets=x11;wayland;fallback-x11;pulseaudio;\ndevices=dri;\n"),
            ("session-bus-socket", "[Context]\nshared=ipc;\nsockets=wayland;fallback-x11;session-bus;\ndevices=dri;\n"),
            ("session-bus-socket-with-backcompat-x11", "[Context]\nshared=ipc;\nsockets=x11;wayland;fallback-x11;session-bus;\ndevices=dri;\n"),
            ("system-bus-socket-with-backcompat-x11", "[Context]\nshared=ipc;\nsockets=x11;wayland;fallback-x11;system-bus;\ndevices=dri;\n"),
            ("devices-all", "[Context]\nshared=ipc;\nsockets=wayland;fallback-x11;\ndevices=all;\n"),
            ("devices-all-with-backcompat-x11", "[Context]\nshared=ipc;\nsockets=x11;wayland;fallback-x11;\ndevices=all;\n"),
            ("session-bus-policy", valid_no_net + "\n[Session Bus Policy]\norg.freedesktop.Notifications=talk\n"),
            ("session-bus-policy-with-backcompat-x11", valid_backcompat_x11 + "\n[Session Bus Policy]\norg.freedesktop.Notifications=talk\n"),
            ("system-bus-policy", valid_no_net + "\n[System Bus Policy]\norg.freedesktop.NetworkManager=talk\n"),
            ("system-bus-policy-with-backcompat-x11", valid_backcompat_x11 + "\n[System Bus Policy]\norg.freedesktop.NetworkManager=talk\n"),
        ]
        for label, text in bad_cases:
            with self.subTest(label=label), self.assertRaises(AssertionError):
                checks.verify_flatpak_permissions(text, expect_network=False)

    def test_verify_flatpak_run_trace(self):
        product = {"name": "yard", "version": "0.1.0", "identifier": "vn.risotech.yard"}
        logs_dir = self.root / "home/.var/app/vn.risotech.yard/data/yard/logs"
        logs_dir.mkdir(parents=True)
        base_records = [
            {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"},
            {"kind": "group-start", "t": 2, "id": 1, "name": "paths-resolve", "fields": {}},
            {"kind": "line", "t": 3, "group": 1, "level": "DEBUG", "target": "yard_paths",
             "message": "logs", "fields": {"path": str(logs_dir)}},
            {"kind": "group-end", "t": 4, "id": 1, "outcome": "success"},
            {"kind": "group-start", "t": 5, "id": 2, "name": "window-open", "fields": {}},
            {"kind": "line", "t": 6, "group": 2, "level": "ERROR",
             "target": "gpui_platform_linux::linux::x11::client",
             "message": "Found no xinput mouse pointers.", "fields": {}},
            {"kind": "group-end", "t": 7, "id": 2, "outcome": "success"},
            {"kind": "group-start", "t": 8, "id": 3, "name": "update-check", "fields": {"current": "0.1.0"}},
            {"kind": "line", "t": 9, "group": 3, "level": "DEBUG", "target": "yard_update::check",
             "message": checks.FLATPAK_SKIP_MESSAGE, "fields": {}},
            {"kind": "group-end", "t": 10, "id": 3, "outcome": "success"},
            {"kind": "group-start", "t": 11, "id": 4, "name": "app-running", "fields": {}},
        ]
        ok_diag = (
            "2026-12-14T16:00:00Z INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n"
            "2026-12-14T16:00:01Z ERROR [gpui_platform_linux::linux::x11::client] Found no xinput mouse pointers.\n"
        )
        summary = checks.verify_flatpak_run_trace(
            jsonl(base_records), ok_diag, product=product, expected_logs_dir=logs_dir,
        )
        self.assertIn("update-check skipped on /.flatpak-info", summary)

        # Reject missing window-open, platform fallback, http-request, marker path leak, unexpected ERROR.
        scenarios = [
            ("missing-window-open", [r for r in base_records if r.get("name") != "window-open"], ok_diag),
            ("missing-update-check", [r for r in base_records if r.get("name") != "update-check" and r.get("group") != 3], ok_diag),
            ("platform-fallback-update", [
                *base_records[:8],
                {"kind": "line", "t": 9, "group": 3, "level": "DEBUG", "target": "yard_update::check",
                 "message": checks.FLATPAK_NOT_ON_SYSTEM_MESSAGE, "fields": {}},
                *base_records[9:],
            ], ok_diag),
            ("http-request-made", [
                *base_records,
                {"kind": "group-start", "t": 12, "id": 5, "name": "http-request", "fields": {}},
            ], ok_diag),
            ("flatpak-info-leak-in-trace", [
                *base_records,
                {"kind": "line", "t": 12, "group": 4, "level": "DEBUG", "target": "yard_update",
                 "message": "found /.flatpak-info", "fields": {}},
            ], ok_diag),
            ("update-host-leak-in-diag", base_records, ok_diag + f"WARN [x] {checks.FLATPAK_UPDATE_HOST}\n"),
            ("unexpected-trace-error", [
                *base_records,
                {"kind": "line", "t": 12, "group": 4, "level": "ERROR", "target": "yard_shell",
                 "message": "unexpected boom", "fields": {}},
            ], ok_diag),
            ("unexpected-diag-error", base_records, ok_diag + "2026-12-14T16:00:02Z ERROR [yard_shell] boom\n"),
        ]
        for label, rows, diag in scenarios:
            with self.subTest(scenario=label), self.assertRaises(AssertionError):
                checks.verify_flatpak_run_trace(
                    jsonl(rows), diag, product=product, expected_logs_dir=logs_dir,
                )

    def test_find_flatpak_x11_window_and_cleanup_flatpak_app(self):
        def win_runner(cmd, **_kw):
            if cmd[0] == "xdotool":
                return 0, "41943042\n", ""
            if cmd[0] == "xprop":
                return 0, 'WM_CLASS(STRING) = "vn.risotech.yard", "vn.risotech.yard"\nWM_NAME(STRING) = "yard"\n', ""
            return 1, "", ""

        win_id, props = checks.find_flatpak_x11_window(
            "vn.risotech.yard", "yard", runner=win_runner, which=lambda _: "/usr/bin/xdotool",
        )
        self.assertEqual(win_id, "41943042")
        self.assertIn("vn.risotech.yard", props)

        fake_home = self.root / "cleanup-home"
        var_app = checks.flatpak_app_data_dir("vn.risotech.yard", home=fake_home)
        (var_app / "data/yard/logs").mkdir(parents=True)
        (var_app / "data/yard/logs/lifecycle.jsonl").write_text("{}\n", encoding="utf-8")

        invoked = []

        def cleanup_runner(cmd, **_kw):
            invoked.append(cmd)
            if "info" in cmd:
                return 1, "", "not installed"
            return 0, "", ""

        notes = checks.cleanup_flatpak_app(
            "vn.risotech.yard",
            home=fake_home,
            runner=cleanup_runner,
            which=lambda _: "/usr/bin/flatpak",
        )
        self.assertFalse(var_app.exists())
        self.assertTrue(any("uninstall" in cmd for cmd in invoked))
        self.assertTrue(any("remote-delete" in cmd for cmd in invoked))
        self.assertTrue(any("Removed user Flatpak app" in n for n in notes))

        # Cleanup fails if flatpak info still reports the app installed.
        with self.assertRaisesRegex(AssertionError, "still succeeded after uninstall"):
            checks.cleanup_flatpak_app(
                "vn.risotech.yard",
                home=fake_home,
                runner=lambda cmd, **_kw: (0, "", ""),
                which=lambda _: "/usr/bin/flatpak",
            )

    def test_flatpak_build_run_cleans_up_even_on_failure(self):
        source = self.make_fake_source()
        results = self.root / "results-fail"
        work_dir = self.root / "work-fail"
        work_dir.mkdir()
        manifest = work_dir / "vn.risotech.yard.json"
        manifest.write_text("{}", encoding="utf-8")
        cleanup_calls = []

        def fake_cleanup(identifier, **_kw):
            cleanup_calls.append(identifier)
            return [f"cleaned {identifier}"]

        with patch.object(checks, "cleanup_flatpak_app", side_effect=fake_cleanup), \
                patch.object(checks.shutil, "which", return_value="/usr/bin/flatpak"), \
                patch.object(checks, "_run_cmd", return_value=(1, "", "simulated builder failure")):
            checks.run_flatpak_build_run_case(
                source, results, self.root / "target", work_dir,
                generated={"product": checks.read_product_toml(source / "app/yard/product.toml"),
                           "manifest_path": manifest},
            )
        # Pre-clean + finally cleanup both ran despite builder failure.
        self.assertEqual(cleanup_calls, ["vn.risotech.yard", "vn.risotech.yard"])
        res_text = (results / "flatpak-build-run/result.txt").read_text(encoding="utf-8")
        self.assertTrue(res_text.startswith("FAIL\n"))
        self.assertIn("simulated builder failure", res_text)

    def test_verify_flatpak_icons_and_installed_flatpak_icons(self):
        identifier = "vn.risotech.yard"
        app_loc = self.root / "flatpak-app-deploy"
        exports_share = self.root / "flatpak-user-exports/share"

        def write_icon(share_root, size, png_size=None, name=None):
            icon_name = f"{identifier}.png" if name is None else name
            target = share_root / f"icons/hicolor/{size}x{size}/apps/{icon_name}"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(make_png(size if png_size is None else png_size))
            return target

        write_icon(app_loc / "files/share", 512)
        write_icon(app_loc / "export/share", 512)
        write_icon(exports_share, 512)
        # Unrelated app icons and icon-theme.cache in shared user exports must be ignored.
        write_icon(exports_share, 512, name="org.flatpak.Builder.png")
        (exports_share / "icons/hicolor/icon-theme.cache").write_bytes(b"cache")

        def loc_runner(cmd, **_kw):
            self.assertIn("--show-location", cmd)
            return 0, str(app_loc) + "\n", ""

        lines, report = checks.verify_installed_flatpak_icons(
            identifier,
            exports_share=exports_share,
            runner=loc_runner,
            which=lambda name: "/usr/bin/flatpak" if name == "flatpak" else None,
        )
        self.assertEqual(len(lines), 3)
        for line in lines:
            self.assertIn("512x512 px", line)
            self.assertIn("bytes", line)
            self.assertIn("no larger icon", line)
        self.assertEqual(report["max_icon_size"], 512)
        self.assertEqual(report["files_share"][0]["width"], 512)
        self.assertEqual(report["files_share"][0]["height"], 512)
        self.assertGreater(report["files_share"][0]["bytes"], 0)
        self.assertEqual(len(report["user_exports_share"]), 1)

        # Reject 1024x1024 icon in any of the three installed locations.
        for label, share_root in (
            ("files-share-1024", app_loc / "files/share"),
            ("export-share-1024", app_loc / "export/share"),
            ("user-exports-1024", exports_share),
        ):
            with self.subTest(case=label):
                oversized = write_icon(share_root, 1024)
                try:
                    with self.assertRaisesRegex(AssertionError, "oversized icon.*1024x1024"):
                        checks.verify_installed_flatpak_icons(
                            identifier,
                            exports_share=exports_share,
                            runner=loc_runner,
                            which=lambda name: "/usr/bin/flatpak" if name == "flatpak" else None,
                        )
                finally:
                    oversized.unlink()

        # Reject 1024x1024 PNG bytes stored under 512x512 directory.
        bad_share = self.root / "bad-png-dim/share"
        write_icon(bad_share, 512, png_size=1024)
        with self.assertRaisesRegex(AssertionError, "1024x1024 exceed max 512x512"):
            checks.verify_flatpak_icons(bad_share, identifier)

        # Reject missing 512x512 icon even if 256x256 exists.
        only_256 = self.root / "only-256/share"
        write_icon(only_256, 256)
        with self.assertRaisesRegex(AssertionError, "missing required 512x512 icon"):
            checks.verify_flatpak_icons(only_256, identifier)

        # flatpak-build-run fails fast if staged Flatpak output contains a 1024x1024 icon.
        source = self.make_fake_source()
        results = self.root / "results-oversized-staged"
        work_dir = self.root / "work-oversized-staged"
        work_dir.mkdir()
        manifest = work_dir / "vn.risotech.yard.json"
        manifest.write_text("{}", encoding="utf-8")
        write_icon(work_dir / "share", 512)
        write_icon(work_dir / "share", 1024)
        with patch.object(checks, "cleanup_flatpak_app", return_value=["cleaned"]), \
                patch.object(checks.shutil, "which", return_value="/usr/bin/flatpak"), \
                patch.object(checks, "_run_cmd", side_effect=AssertionError("builder should not run")):
            info = checks.run_flatpak_build_run_case(
                source, results, self.root / "target", work_dir,
                generated={"product": checks.read_product_toml(source / "app/yard/product.toml"),
                           "manifest_path": manifest},
            )
        self.assertFalse(info["installed"])
        res_text = (results / "flatpak-build-run/result.txt").read_text(encoding="utf-8")
        self.assertTrue(res_text.startswith("FAIL\n"))
        self.assertIn("oversized icon", res_text)
        self.assertIn("1024x1024", res_text)

    def test_non_linux_host_skips_cleanly(self):
        out = self.root / "results-win"
        with patch.object(checks, "is_linux_host", return_value=False):
            checks.main(self.root / "yard", out)
        self.assertFalse(out.exists())

    def make_extracted_package_tree(self, root, *, fmt, version="0.1.0", license_text=None):
        root = Path(root)
        desktop_text = "\n".join([
            "[Desktop Entry]",
            "Version=1.0",
            "Type=Application",
            "Name=yard",
            "Exec=yard %U",
            "TryExec=yard",
            "Icon=vn.risotech.yard",
            "StartupNotify=true",
            "StartupWMClass=vn.risotech.yard",
            f"MimeType=x-scheme-handler/yard;{checks.PACKAGE_FILE_TYPE_MIME};",
            f"Comment={checks.EXPECTED_ESCAPED_COMMENT}",
            f"Categories={checks.EXPECTED_CATEGORIES_VALUE}",
        ]) + "\n"
        mime_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
            f'  <mime-type type="{checks.PACKAGE_FILE_TYPE_MIME}">\n'
            f"    <comment>{checks.PACKAGE_FILE_TYPE_NAME}</comment>\n"
            f'    <glob pattern="*.{checks.PACKAGE_FILE_TYPE_EXT}"/>\n'
            "  </mime-type>\n"
            "</mime-info>\n"
        )
        lic_rel = "usr/share/doc/yard/copyright" if fmt == "deb" else "usr/share/licenses/yard/LICENSE"
        files = {
            "usr/bin/yard": b"\x7fELF" + b"\x00" * 64,
            "usr/share/applications/vn.risotech.yard.desktop": desktop_text.encode("utf-8"),
            "usr/share/icons/hicolor/512x512/apps/vn.risotech.yard.png": make_png(512),
            "usr/share/icons/hicolor/1024x1024/apps/vn.risotech.yard.png": make_png(1024),
            "usr/share/mime/packages/vn.risotech.yard.xml": mime_xml.encode("utf-8"),
            "usr/share/metainfo/vn.risotech.yard.metainfo.xml": rendered_metainfo(version=version).encode("utf-8"),
            lic_rel: (checks.PACKAGE_LICENSE_TEXT if license_text is None else license_text).encode("utf-8"),
            **{f"usr/share/doc/yard/{n}": f"notice {n}\n".encode("utf-8") for n in checks.NOTICES},
        }
        for rel, data in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

    def test_prepare_config_version_override_and_extra_files(self):
        source = self.make_fake_source()
        cfg, text, _icon, _meta = checks.prepare_config(
            source,
            self.root / "pkg-cfg-v2",
            checks._package_extra_toml(),
            metainfo_rel=checks.PLANTED_META_REL,
            metainfo_xml=checks.render_metainfo_template("vn.risotech.yard"),
            version_override="0.1.1",
            extra_files={checks.PACKAGE_LICENSE_REL: checks.PACKAGE_LICENSE_TEXT},
        )
        self.assertIn('version = "0.1.1"', text)
        lic_file = cfg.parent / checks.PACKAGE_LICENSE_REL
        self.assertTrue(lic_file.is_file())
        self.assertIn(checks.PACKAGE_LICENSE_SENTINEL, lic_file.read_text(encoding="utf-8"))

    def test_verify_package_bundle_run_deb_and_rpm_happy_and_leaks(self):
        source = self.make_fake_source()
        product = checks.read_product_toml(source / "app/yard/product.toml")
        for fmt, tool in (("deb", "cargo-deb"), ("rpm", "cargo-generate-rpm")):
            with self.subTest(fmt=fmt):
                cfg = (self.root / f"pkg-{fmt}/product.toml").resolve()
                cfg.parent.mkdir(parents=True, exist_ok=True)
                cfg.write_text("", encoding="utf-8")
                out_dir = self.root / f"pkg-out-{fmt}"
                out_dir.mkdir(parents=True, exist_ok=True)
                pkg_name = checks.expected_package_filename(fmt, "yard", "0.1.0", "x86_64")
                pkg_path = out_dir / pkg_name
                pkg_path.write_bytes(b"fake-package-bytes-" + fmt.encode("ascii"))
                digest = hashlib.sha256(pkg_path.read_bytes()).hexdigest()

                records = [
                    {"kind": "run-start", "t": 1, "name": "xtask", "version": "0.1.0", "os": "linux"},
                    {"kind": "group-start", "t": 2, "id": 1, "parent": None, "name": "bundle-linux",
                     "fields": {"config": str(cfg), "dev": False, "format": fmt}},
                    {"kind": "group-start", "t": 3, "id": 2, "parent": 1, "name": "build-config-read",
                     "fields": {"file": str(cfg)}},
                    {"kind": "group-end", "t": 4, "id": 2, "outcome": "success"},
                    {"kind": "line", "t": 5, "group": 1, "level": "DEBUG", "target": "xtask::dev::bundle::linux::packages",
                     "message": "metadata", "fields": {}},
                    {"kind": "line", "t": 6, "group": 1, "level": "DEBUG", "target": "xtask::dev::bundle::linux::packages",
                     "message": "package tool finished", "fields": {"tool": tool, "status": 0}},
                    {"kind": "line", "t": 7, "group": 1, "level": "DEBUG", "target": "xtask::dev::bundle::linux::packages",
                     "message": "publish", "fields": {}},
                    {"kind": "group-end", "t": 8, "id": 1, "outcome": "success"},
                    {"kind": "run-end", "t": 9},
                ]
                res = {
                    "returncode": 0,
                    "stdout": "\n".join((*checks.PACKAGE_STEPS, f"sha256 {digest}", str(pkg_path))) + "\n",
                    "stderr": "",
                    "lifecycle": jsonl(records),
                    "xtask_log": "2026-12-14T16:00:00Z INFO [yard_log] starting\n",
                    "elapsed": 12.3,
                }
                evidence, got_pkg, got_sha = checks.verify_package_bundle_run(
                    res,
                    fmt=fmt,
                    arch="x86_64",
                    product=product,
                    config=cfg,
                    out_dir=out_dir,
                    allowed_config_paths=(str(cfg),),
                    disallowed_markers=(str(self.root), out_dir.name, checks.PACKAGE_LICENSE_FILE),
                    planted_content_markers=checks._package_planted_content(),
                )
                self.assertEqual(got_pkg, pkg_path)
                self.assertEqual(got_sha, digest)
                self.assertIn(f"tool={tool} status=0", evidence[0])

                # Reject maintainer leak into xtask.log.
                leaked = dict(res, xtask_log=f"INFO {checks.PACKAGE_MAINTAINER_EMAIL}\n")
                with self.assertRaisesRegex(AssertionError, "leaked"):
                    checks.verify_package_bundle_run(
                        leaked,
                        fmt=fmt, arch="x86_64", product=product, config=cfg, out_dir=out_dir,
                        allowed_config_paths=(str(cfg),), disallowed_markers=(),
                        planted_content_markers=checks._package_planted_content(),
                    )

    def test_inspect_binary_needed_libraries(self):
        bin_path = self.root / "yard"
        bin_path.write_bytes(b"\x7fELF")
        readelf_out = "\n".join([
            "Dynamic section at offset 0x100 contains 30 entries:",
            "  Tag        Type                         Name/Value",
            " 0x0000000000000001 (NEEDED)             Shared library: [libxkbcommon-x11.so.0]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libxkbcommon.so.0]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libxcb.so.1]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libgcc_s.so.1]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libm.so.6]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libc.so.6]",
            " 0x0000000000000001 (NEEDED)             Shared library: [ld-linux-x86-64.so.2]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libc.so.6]",
        ]) + "\n"
        info = checks.inspect_binary_needed_libraries(
            bin_path,
            runner=lambda cmd, **_kw: (0, readelf_out, ""),
            which=lambda name: f"/usr/bin/{name}" if name == "readelf" else None,
        )
        self.assertEqual(info["tool"], "readelf -d")
        self.assertTrue(info["direct"])
        self.assertEqual(
            info["needed"],
            [
                "libxkbcommon-x11.so.0",
                "libxkbcommon.so.0",
                "libxcb.so.1",
                "libgcc_s.so.1",
                "libm.so.6",
                "libc.so.6",
                "ld-linux-x86-64.so.2",
            ],
        )

        # Fallback to objdump -p when readelf is absent.
        objdump_out = "Dynamic Section:\n  NEEDED               libxcb.so.1\n  NEEDED               libc.so.6\n"
        obj_info = checks.inspect_binary_needed_libraries(
            bin_path,
            runner=lambda cmd, **_kw: (0, objdump_out, ""),
            which=lambda name: "/usr/bin/objdump" if name == "objdump" else None,
        )
        self.assertEqual(obj_info["tool"], "objdump -p")
        self.assertTrue(obj_info["direct"])
        self.assertEqual(obj_info["needed"], ["libxcb.so.1", "libc.so.6"])

        # Fallback to ldd when neither readelf nor objdump is available.
        ldd_out = "\n".join([
            "\tlinux-vdso.so.1 (0x00007fff)",
            "\tlibxcb.so.1 => /lib/x86_64-linux-gnu/libxcb.so.1 (0x00007f01)",
            "\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f02)",
            "\t/lib64/ld-linux-x86-64.so.2 (0x00007f03)",
        ]) + "\n"
        ldd_info = checks.inspect_binary_needed_libraries(
            bin_path,
            runner=lambda cmd, **_kw: (0, ldd_out, ""),
            which=lambda name: "/usr/bin/ldd" if name == "ldd" else None,
        )
        self.assertEqual(ldd_info["tool"], "ldd")
        self.assertFalse(ldd_info["direct"])
        self.assertEqual(ldd_info["needed"], ["libxcb.so.1", "libc.so.6", "ld-linux-x86-64.so.2"])

        with self.assertRaisesRegex(AssertionError, "missing libraries"):
            checks.inspect_binary_needed_libraries(
                bin_path,
                runner=lambda cmd, **_kw: (0, "\tlibxcb.so.1 => not found\n", ""),
                which=lambda name: "/usr/bin/ldd" if name == "ldd" else None,
            )

        with self.assertRaisesRegex(AssertionError, "no DT_NEEDED"):
            checks.inspect_binary_needed_libraries(
                bin_path,
                runner=lambda cmd, **_kw: (0, "Dynamic section is empty\n", ""),
                which=lambda name: "/usr/bin/readelf" if name == "readelf" else None,
            )

        with self.assertRaisesRegex(AssertionError, "Required ELF inspection tool"):
            checks.inspect_binary_needed_libraries(bin_path, which=lambda _name: None)

    def test_analyze_and_verify_package_dependencies(self):
        # Exact DT_NEEDED set from YARD's real Linux binary at the pin (pure-Rust cosmic-text/fontdb;
        # no libfontconfig or libfreetype linked).
        real_needed = [
            "libxkbcommon-x11.so.0",
            "libxkbcommon.so.0",
            "libxcb.so.1",
            "libgcc_s.so.1",
            "libm.so.6",
            "libc.so.6",
            "ld-linux-x86-64.so.2",
        ]
        # Exact real .deb Depends from run 49292814086.
        deb_deps = "libc6 (>= 2.39), libxcb1 (>= 1.12), libxkbcommon-x11-0 (>= 0.5.0), libxkbcommon0 (>= 0.5.0)"
        analysis = checks.verify_package_dependencies("deb", deb_deps, binary_needed=real_needed)
        self.assertEqual(analysis["missing_linked"], [])
        self.assertEqual(analysis["binary_needed"], real_needed)
        self.assertEqual(analysis["missing_dlopen"], ["libwayland-client", "libvulkan"])
        self.assertIsNotNone(analysis["yard_finding"])
        self.assertIn("YARD finding:", analysis["yard_finding"])

        # Exact real .rpm Requires from run 49292814086.
        rpm_reqs = "\n".join([
            "/bin/sh",
            "ld-linux-x86-64.so.2()(64bit)",
            "ld-linux-x86-64.so.2(GLIBC_2.3)(64bit)",
            "libc.so.6()(64bit)",
            "libc.so.6(GLIBC_2.39)(64bit)",
            "libgcc_s.so.1()(64bit)",
            "libm.so.6()(64bit)",
            "libxcb.so.1()(64bit)",
            "libxkbcommon-x11.so.0()(64bit)",
            "libxkbcommon-x11.so.0(V_0.5.0)(64bit)",
            "libxkbcommon.so.0()(64bit)",
            "libxkbcommon.so.0(V_0.5.0)(64bit)",
            "rtld(GNU_HASH)",
        ])
        rpm_analysis = checks.verify_package_dependencies("rpm", rpm_reqs, binary_needed=real_needed)
        self.assertEqual(rpm_analysis["missing_linked"], [])
        self.assertEqual(rpm_analysis["missing_dlopen"], ["libwayland-client", "libvulkan"])
        self.assertIn(".rpm Requires", rpm_analysis["yard_finding"])

        # When both dlopen libs ARE declared, no finding is emitted.
        rpm_with_dlopen = rpm_reqs + "\nlibwayland-client.so.0()(64bit)\nlibvulkan.so.1()(64bit)\n"
        full_analysis = checks.verify_package_dependencies("rpm", rpm_with_dlopen, binary_needed=real_needed)
        self.assertEqual(full_analysis["missing_dlopen"], [])
        self.assertIsNone(full_analysis["yard_finding"])

        # Missing a library that the binary actually links MUST fail (and libxkbcommon-x11-0 must not satisfy libxkbcommon.so.0).
        with self.assertRaisesRegex(AssertionError, "missing libraries linked by the built binary"):
            checks.verify_package_dependencies(
                "deb",
                "libc6 (>= 2.39), libxcb1 (>= 1.12), libxkbcommon-x11-0 (>= 0.5.0)",
                binary_needed=real_needed,
            )
        with self.assertRaisesRegex(AssertionError, "libfontconfig.so.1"):
            checks.verify_package_dependencies(
                "deb",
                deb_deps,
                binary_needed=[*real_needed, "libfontconfig.so.1"],
            )
        with self.assertRaisesRegex(AssertionError, "libxcb.so.1"):
            checks.verify_package_dependencies(
                "rpm",
                "\n".join(line for line in rpm_reqs.splitlines() if "libxcb" not in line),
                binary_needed=real_needed,
            )
        with self.assertRaisesRegex(AssertionError, "is empty"):
            checks.verify_package_dependencies("deb", "", binary_needed=real_needed)

        # Non-direct ldd fallback tolerates transitive libraries (e.g. libXau.so.6) while still requiring libc.
        ldd_analysis = checks.verify_package_dependencies(
            "deb",
            deb_deps,
            binary_needed=[*real_needed, "libXau.so.6"],
            inspection_tool="ldd",
            direct=False,
        )
        self.assertIn("libXau.so.6", ldd_analysis["missing_linked"])
        with self.assertRaisesRegex(AssertionError, "missing core C library"):
            checks.verify_package_dependencies(
                "deb",
                "libxcb1 (>= 1.12)",
                binary_needed=["libc.so.6", "libxcb.so.1"],
                inspection_tool="ldd",
                direct=False,
            )

    def test_verify_deb_and_rpm_packages_happy_and_failure_modes(self):
        source = self.make_fake_source()
        product = checks.read_product_toml(source / "app/yard/product.toml")
        readelf_out = "\n".join([
            " 0x0000000000000001 (NEEDED)             Shared library: [libxkbcommon-x11.so.0]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libxkbcommon.so.0]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libxcb.so.1]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libgcc_s.so.1]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libm.so.6]",
            " 0x0000000000000001 (NEEDED)             Shared library: [libc.so.6]",
            " 0x0000000000000001 (NEEDED)             Shared library: [ld-linux-x86-64.so.2]",
        ]) + "\n"
        deb_path = self.root / "yard_0.1.0_amd64.deb"
        deb_path.write_bytes(b"deb")
        deb_info = (
            " new Debian package, version 2.0.\n"
            " size 1000 bytes: control archive=100 bytes.\n"
            " Package: yard\n"
            " Version: 0.1.0\n"
            " Architecture: amd64\n"
            f" Maintainer: {checks.PACKAGE_MAINTAINER}\n"
            " Depends: libc6 (>= 2.39), libxcb1 (>= 1.12), libxkbcommon-x11-0 (>= 0.5.0), libxkbcommon0 (>= 0.5.0)\n"
            f" Description: {checks.PACKAGE_DESCRIPTION}\n"
        )
        deb_contents = "\n".join([
            "drwxr-xr-x root/root 0 2026-12-14 00:00 ./usr/",
            "-rwxr-xr-x root/root 68 2026-12-14 00:00 ./usr/bin/yard",
            "-rw-r--r-- root/root 10 2026-12-14 00:00 ./usr/share/applications/vn.risotech.yard.desktop",
            "-rw-r--r-- root/root 10 2026-12-14 00:00 ./usr/share/icons/hicolor/512x512/apps/vn.risotech.yard.png",
            "-rw-r--r-- root/root 10 2026-12-14 00:00 ./usr/share/icons/hicolor/1024x1024/apps/vn.risotech.yard.png",
            "-rw-r--r-- root/root 10 2026-12-14 00:00 ./usr/share/mime/packages/vn.risotech.yard.xml",
            "-rw-r--r-- root/root 10 2026-12-14 00:00 ./usr/share/metainfo/vn.risotech.yard.metainfo.xml",
            "-rw-r--r-- root/root 10 2026-12-14 00:00 ./usr/share/doc/yard/copyright",
            *(f"-rw-r--r-- root/root 10 2026-12-14 00:00 ./usr/share/doc/yard/{n}" for n in checks.NOTICES),
        ]) + "\n"

        def deb_runner(cmd, **_kw):
            if "-I" in cmd:
                return 0, deb_info, ""
            if "-c" in cmd:
                return 0, deb_contents, ""
            if "-x" in cmd:
                self.make_extracted_package_tree(cmd[-1], fmt="deb")
                return 0, "", ""
            if "-d" in cmd:
                return 0, readelf_out, ""
            return 1, "", "unexpected"

        ev, dep_analysis, artifacts = checks.verify_deb_package(
            deb_path,
            product=product,
            arch="x86_64",
            icon_width=1024,
            extract_dir=self.root / "deb-ext",
            runner=deb_runner,
            validator_runner=lambda _t, _a: (0, "OK\n", ""),
            which=lambda name: f"/usr/bin/{name}",
        )
        self.assertTrue(any("YARD finding:" in line for line in ev))
        self.assertIn("dependency-analysis.json", artifacts)
        self.assertIn("binary-needed.txt", artifacts)
        self.assertEqual(dep_analysis["missing_linked"], [])
        self.assertEqual(dep_analysis["inspection_tool"], "readelf -d")

        # Reject deb missing a binary-linked library.
        bad_deb_info = deb_info.replace(", libxcb1 (>= 1.12)", "")
        with self.assertRaisesRegex(AssertionError, "libxcb.so.1"):
            checks.verify_deb_package(
                deb_path,
                product=product, arch="x86_64", icon_width=1024, extract_dir=self.root / "deb-ext-missing-dep",
                runner=lambda cmd, **_kw: (0, bad_deb_info, "") if "-I" in cmd else deb_runner(cmd),
                validator_runner=lambda _t, _a: (0, "OK\n", ""),
                which=lambda name: f"/usr/bin/{name}",
            )

        # Reject install.sh in deb contents.
        with self.assertRaisesRegex(AssertionError, "install.sh"):
            checks.verify_deb_package(
                deb_path,
                product=product, arch="x86_64", icon_width=1024, extract_dir=self.root / "deb-ext-bad",
                runner=lambda cmd, **_kw: (0, deb_info, "") if "-I" in cmd else (
                    (0, deb_contents + "-rwxr-xr-x root/root 1 2026-12-14 00:00 ./usr/share/yard/install.sh\n", "")
                    if "-c" in cmd else (0, "", "")
                ),
                validator_runner=lambda _t, _a: (0, "OK\n", ""),
                which=lambda name: f"/usr/bin/{name}",
            )

        # RPM happy path.
        rpm_path = self.root / "yard-0.1.0-1.x86_64.rpm"
        rpm_path.write_bytes(b"rpm")
        rpm_info = (
            "Name        : yard\n"
            "Version     : 0.1.0\n"
            "Release     : 1\n"
            "Architecture: x86_64\n"
            f"License     : {checks.PACKAGE_LICENSE}\n"
            f"Summary     : {checks.PACKAGE_DESCRIPTION}\n"
            "Description :\n"
            f"{checks.PACKAGE_DESCRIPTION}\n"
        )
        rpm_contents = "\n".join([
            "/usr/bin/yard",
            "/usr/share/applications/vn.risotech.yard.desktop",
            "/usr/share/icons/hicolor/512x512/apps/vn.risotech.yard.png",
            "/usr/share/icons/hicolor/1024x1024/apps/vn.risotech.yard.png",
            "/usr/share/mime/packages/vn.risotech.yard.xml",
            "/usr/share/metainfo/vn.risotech.yard.metainfo.xml",
            "/usr/share/licenses/yard/LICENSE",
            *(f"/usr/share/doc/yard/{n}" for n in checks.NOTICES),
        ]) + "\n"
        rpm_requires = "\n".join([
            "ld-linux-x86-64.so.2()(64bit)",
            "libc.so.6()(64bit)",
            "libgcc_s.so.1()(64bit)",
            "libm.so.6()(64bit)",
            "libxcb.so.1()(64bit)",
            "libxkbcommon-x11.so.0()(64bit)",
            "libxkbcommon.so.0()(64bit)",
        ]) + "\n"

        def rpm_runner(cmd, **_kw):
            if "-qip" in cmd:
                return 0, rpm_info, ""
            if "-qlp" in cmd:
                return 0, rpm_contents, ""
            if "-qRp" in cmd:
                return 0, rpm_requires, ""
            if "-d" in cmd:
                return 0, readelf_out, ""
            return 1, "", "unexpected"

        r_ev, r_dep, r_art = checks.verify_rpm_package(
            rpm_path,
            product=product,
            arch="x86_64",
            icon_width=1024,
            extract_dir=self.root / "rpm-ext",
            runner=rpm_runner,
            extractor=lambda _p, d: self.make_extracted_package_tree(d, fmt="rpm"),
            validator_runner=lambda _t, _a: (0, "OK\n", ""),
            which=lambda name: f"/usr/bin/{name}",
        )
        self.assertTrue(any("YARD finding:" in line for line in r_ev))
        self.assertIn("requires.txt", r_art)
        self.assertIn("binary-needed.txt", r_art)
        self.assertEqual(r_dep["missing_linked"], [])

        # Reject rpm missing a binary-linked library.
        bad_rpm_req = "\n".join(line for line in rpm_requires.splitlines() if "libxkbcommon.so.0" not in line) + "\n"
        with self.assertRaisesRegex(AssertionError, "libxkbcommon.so.0"):
            checks.verify_rpm_package(
                rpm_path,
                product=product, arch="x86_64", icon_width=1024, extract_dir=self.root / "rpm-ext-missing-dep",
                runner=lambda cmd, **_kw: (0, bad_rpm_req, "") if "-qRp" in cmd else rpm_runner(cmd),
                extractor=lambda _p, d: self.make_extracted_package_tree(d, fmt="rpm"),
                validator_runner=lambda _t, _a: (0, "OK\n", ""),
                which=lambda name: f"/usr/bin/{name}",
            )

        # Reject missing 1024x1024 icon in tarball, .deb, and .rpm when source icon is 1024px.
        out_no_1024 = self.root / "tar-no-1024"
        archive_no_1024, digest_no_1024 = self.make_linux_bundle(out_no_1024, icon_width=512, with_metadata=False)
        cfg_default = (source / "app/yard/product.toml").resolve()
        res_no_1024 = self.valid_bundle_result(
            cfg_default, archive_no_1024, digest_no_1024, with_metadata=False, include_span_config=False,
        )
        with self.assertRaisesRegex(AssertionError, "1024x1024"):
            checks.verify_bundle_run(
                res_no_1024,
                arch="x86_64",
                product=product,
                config=cfg_default,
                out_dir=out_no_1024,
                unpack_dir=self.root / "tar-no-1024-unpack",
                icon_width=1024,
                expect_metadata=False,
                allowed_config_paths=(str(cfg_default),),
                disallowed_markers=(),
                planted_content_markers=(),
                validator_runner=lambda _t, _a: (0, "OK\n", ""),
            )

        deb_no_1024 = "\n".join(line for line in deb_contents.splitlines() if "1024x1024" not in line) + "\n"
        with self.assertRaisesRegex(AssertionError, "1024x1024"):
            checks.verify_deb_package(
                deb_path,
                product=product, arch="x86_64", icon_width=1024, extract_dir=self.root / "deb-ext-no-1024",
                runner=lambda cmd, **_kw: (0, deb_no_1024, "") if "-c" in cmd else deb_runner(cmd),
                validator_runner=lambda _t, _a: (0, "OK\n", ""),
                which=lambda name: f"/usr/bin/{name}",
            )

        rpm_no_1024 = "\n".join(line for line in rpm_contents.splitlines() if "1024x1024" not in line) + "\n"
        with self.assertRaisesRegex(AssertionError, "1024x1024"):
            checks.verify_rpm_package(
                rpm_path,
                product=product, arch="x86_64", icon_width=1024, extract_dir=self.root / "rpm-ext-no-1024",
                runner=lambda cmd, **_kw: (0, rpm_no_1024, "") if "-qlp" in cmd else rpm_runner(cmd),
                extractor=lambda _p, d: self.make_extracted_package_tree(d, fmt="rpm"),
                validator_runner=lambda _t, _a: (0, "OK\n", ""),
                which=lambda name: f"/usr/bin/{name}",
            )

        # Reject missing licence text in extracted RPM LICENSE.
        with self.assertRaisesRegex(AssertionError, "licence|GPL"):
            checks.verify_rpm_package(
                rpm_path,
                product=product, arch="x86_64", icon_width=1024, extract_dir=self.root / "rpm-ext-gpl",
                runner=rpm_runner,
                extractor=lambda _p, d: self.make_extracted_package_tree(
                    d, fmt="rpm", license_text="GNU GENERAL PUBLIC LICENSE\n",
                ),
                validator_runner=lambda _t, _a: (0, "OK\n", ""),
                which=lambda name: f"/usr/bin/{name}",
            )

    def test_container_lifecycle_scripts_and_output_verification(self):
        import subprocess as _subprocess

        for fmt in ("deb", "rpm"):
            script = checks.build_container_lifecycle_script(fmt)
            for shell in ("sh", "bash"):
                proc = _subprocess.run([shell, "-n"], input=script, text=True, capture_output=True)
                self.assertEqual(proc.returncode, 0, f"{fmt} {shell} -n failed: {proc.stderr}")
            self.assertIn("xvfb-run", script)
            if fmt == "deb":
                self.assertIn("apt-get install", script)
                self.assertIn("apt-get remove", script)
            else:
                self.assertIn("dnf install", script)
                self.assertIn("dnf upgrade", script)
                self.assertIn("dnf remove", script)

        product = {"name": "yard", "version": "0.1.0", "identifier": "vn.risotech.yard"}
        for scenario in ("declared-window", "vulkan-window", "run-start-only"):
            with self.subTest(scenario=scenario):
                out_dir = self.root / f"cont-{scenario}"
                out_dir.mkdir(parents=True)
                seed_root_refusal(out_dir)
                (out_dir / "v1-installed-version.txt").write_text("0.1.0\n", encoding="utf-8")
                (out_dir / "v1-ldd.txt").write_text("\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6\n", encoding="utf-8")
                v1_rows = [{"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"}]
                if scenario == "declared-window":
                    v1_rows.append({"kind": "group-start", "t": 2, "id": 1, "name": "window-open", "fields": {}})
                    (out_dir / "v1-declared-deps-window-id.txt").write_text("12345\n", encoding="utf-8")
                (out_dir / "v1-declared-deps-lifecycle.jsonl").write_text(jsonl(v1_rows), encoding="utf-8")
                if scenario == "vulkan-window":
                    vk_rows = [*v1_rows, {"kind": "group-start", "t": 2, "id": 1, "name": "window-open", "fields": {}}]
                    (out_dir / "v1-with-vulkan-lifecycle.jsonl").write_text(jsonl(vk_rows), encoding="utf-8")
                    (out_dir / "v1-with-vulkan-window-id.txt").write_text("67890\n", encoding="utf-8")
                elif scenario == "run-start-only":
                    (out_dir / "v1-with-vulkan-lifecycle.jsonl").write_text(jsonl(v1_rows), encoding="utf-8")
                    (out_dir / "v1-with-vulkan-stderr.log").write_text("No Vulkan adapters\n", encoding="utf-8")
                (out_dir / "v2-installed-version.txt").write_text("0.1.1\n", encoding="utf-8")
                v2_rows = [{"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.1", "os": "linux"}]
                (out_dir / "v2-upgraded-lifecycle.jsonl").write_text(jsonl(v2_rows), encoding="utf-8")
                (out_dir / "post-remove-status.txt").write_text("not-installed\n", encoding="utf-8")
                (out_dir / "post-remove-verified.txt").write_text("all-files-gone\n", encoding="utf-8")

                ev, summary, artifacts = checks.verify_container_lifecycle_outputs(
                    out_dir, fmt="deb", product=product, v1_version="0.1.0", v2_version="0.1.1",
                )
                self.assertEqual(len(ev), 4)
                self.assertIn("container-summary.json", artifacts)
                if scenario == "declared-window":
                    self.assertIn("declared deps alone", summary["run_note"])
                elif scenario == "vulkan-window":
                    self.assertIn("needed Vulkan/Mesa", summary["run_note"])
                else:
                    self.assertIn("no window opened under Xvfb", summary["run_note"])

        # Reject wrong v2 run-start version (upgrade didn't replace binary).
        bad_dir = self.root / "cont-declared-window"
        (bad_dir / "v2-upgraded-lifecycle.jsonl").write_text(
            jsonl([{"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"}]),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(AssertionError, "run-start mismatch"):
            checks.verify_container_lifecycle_outputs(
                bad_dir, fmt="deb", product=product, v1_version="0.1.0", v2_version="0.1.1",
            )

    def test_report_rows_linux_and_empty_windows(self):
        feature = json.loads((FEATURE_DIR / "feature.json").read_text(encoding="utf-8"))
        statuses = {
            "linux-metadata-bundle": ("PASS", "ok"),
            "linux-metadata-refused": ("FAIL", "Original failure detail"),
            "linux-metadata-absent": ("PASS", "ok"),
            "flatpak-manifest": ("PASS", "ok"),
            "flatpak-build-run": ("PASS", "Built vn.risotech.yard offline (42.5s)"),
            "flatpak-portals": ("PASS", "Verified Flatpak portals in 18.2s using the OpenFile fallback (YARD#219)."),
            "linux-package-deb": ("PASS", "ok"),
            "linux-package-rpm": ("PASS", "ok"),
        }
        report_root = self.root / "report-results"
        (report_root / "linux-package-deb").mkdir(parents=True)
        (report_root / "linux-package-deb/dependency-analysis.json").write_text(
            json.dumps({"yard_finding": "YARD finding: .deb Depends omits libvulkan"}), encoding="utf-8",
        )
        report = SimpleNamespace(
            ROOT=report_root,
            read_case=lambda name, os_name: {
                "case": name,
                "status": statuses[name][0],
                "detail": statuses[name][1],
                "evidence": [],
            },
        )
        linux_rows = report_mod.rows(report, feature, "linux")
        self.assertEqual([r["case"] for r in linux_rows], list(checks.LINUX_CASES))
        self.assertIn("desktop-file-validate", linux_rows[0]["detail"])
        self.assertIn("appstreamcli validate --no-net", linux_rows[0]["detail"])
        self.assertEqual(linux_rows[1]["detail"], "Original failure detail")
        self.assertIn("StartupWMClass", linux_rows[2]["detail"])
        self.assertIn("vendor.tar", linux_rows[3]["detail"])
        self.assertIn("flatpak-builder-lint manifest", linux_rows[3]["detail"])
        self.assertIn("42.5s", linux_rows[4]["detail"])
        self.assertIn("OpenURI portal", linux_rows[5]["detail"])
        self.assertIn("OpenFile fallback (YARD#219)", linux_rows[5]["detail"])
        self.assertNotIn("OpenDirectory", linux_rows[5]["detail"])
        self.assertIn("18.2s", linux_rows[5]["detail"])
        self.assertIn("dpkg-deb", linux_rows[6]["detail"])
        self.assertIn("YARD finding: .deb Depends omits libvulkan", linux_rows[6]["detail"])
        self.assertIn("rpm -qip/-qlp/-qRp", linux_rows[7]["detail"])
        self.assertEqual(report_mod.rows(report, feature, "windows"), [])

    def test_feature_registration_workflow_provisioning_and_linux_only_results_render(self):
        plan = features_mod.selected_features("linux-flatpak")
        self.assertEqual(len(plan), 1)
        feature = plan[0]
        self.assertEqual(feature["commit"], EXPECTED_COMMIT)
        self.assertIsNone(feature["tour"])
        self.assertEqual(feature["cases"]["linux"], list(checks.LINUX_CASES))
        self.assertEqual(feature["cases"]["windows"], [])
        self.assertEqual(feature["no_app_cases"], list(checks.NO_APP_CASES))
        self.assertEqual(features_mod.issue_matrix(plan), [])

        listed = (REPO / "features.txt").read_text(encoding="utf-8").strip().split(",")
        self.assertIn("linux-flatpak", listed)

        workflow = (REPO / ".github/workflows/runner-tests.yml").read_text(encoding="utf-8")
        self.assertIn(",linux-flatpak", workflow)
        self.assertIn('if [[ ",$YARD_FEATURES," == *,linux-flatpak,* ]]; then', workflow)
        self.assertIn(
            "desktop-file-utils appstream flatpak flatpak-builder elfutils rpm cpio libarchive-tools",
            workflow,
        )
        self.assertNotIn("flatpak-cargo-generator", workflow)
        self.assertIn("cargo-deb --version 3.8.0", workflow)
        self.assertIn("cargo-generate-rpm --version 0.21.1", workflow)
        self.assertIn("cargo install --locked", workflow)
        self.assertIn("~/.local/share/yard-linux-pkg-tools", workflow)
        self.assertIn("org.freedesktop.Platform//26.08", workflow)
        self.assertIn("org.freedesktop.Sdk//26.08", workflow)
        self.assertIn("org.freedesktop.Sdk.Extension.rust-stable//26.08", workflow)
        self.assertIn("org.flatpak.Builder", workflow)
        self.assertIn("~/.local/share/flatpak", workflow)
        self.assertIn("~/.cache/yard-flatpak-builder-state", workflow)
        self.assertIn("flatpak-builder-vendor-", workflow)

        # Verify shared results.py handles Linux-only feature cleanly on Windows.
        win_results = self.root / "win-results"
        win_results.mkdir()
        (win_results / "system.txt").write_text("Windows Server 2025\n", encoding="utf-8")
        summary_file = self.root / "step-summary.md"
        env = {
            "RESULTS": str(win_results),
            "YARD_FEATURES": "linux-flatpak",
            "GITHUB_SERVER_URL": "https://github.invalid",
            "GITHUB_REPOSITORY": "org/repo",
            "GITHUB_RUN_ID": "123",
            "GITHUB_STEP_SUMMARY": str(summary_file),
            "RECORD_RESULTS": "false",
        }
        import subprocess as _subprocess
        import sys as _sys
        sub_env = {**os.environ, **env}
        render_proc = _subprocess.run(
            [_sys.executable, str(REPO / "scripts/results.py"), "render", "windows"],
            env=sub_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(render_proc.returncode, 0, render_proc.stderr)
        verify_proc = _subprocess.run(
            [_sys.executable, str(REPO / "scripts/results.py"), "verify"],
            env=sub_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(verify_proc.returncode, 0, verify_proc.stderr)
        rendered = json.loads((win_results / "results.json").read_text(encoding="utf-8"))
        self.assertEqual(rendered["os"], "windows")
        self.assertEqual(rendered["results"], [])
        self.assertEqual(rendered["blocked_count"], 0)

    def make_fake_fixture_source(self):
        source = self.make_fake_source()
        (source / "LICENSE").write_text(
            "GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n",
            encoding="utf-8",
        )
        fix_dir = source / checks.FIXTURE_REL_DIR
        fix_dir.mkdir(parents=True, exist_ok=True)
        (fix_dir / "product.toml").write_text(
            'name = "yard"\n'
            'version = "0.1.0"\n'
            'identifier = "vn.risotech.yard"\n'
            'url_scheme = "yard"\n'
            'icon = "../../app/yard/icon.png"\n\n'
            "[[file_types]]\n"
            'name = "YARD Fixture Note"\n'
            'extensions = ["yardnote"]\n'
            'mime_type = "application/x-yard-fixture-note"\n\n'
            "[release.linux]\n"
            f'comment = "{checks.FIXTURE_COMMENT}"\n'
            'categories = ["Utility", "Development"]\n'
            'metainfo = "metainfo.xml"\n'
            f'license = "{checks.FIXTURE_LICENSE}"\n'
            'license_file = "../../LICENSE"\n'
            f'description = "{checks.FIXTURE_DESCRIPTION}"\n'
            f'maintainer = "{checks.FIXTURE_MAINTAINER}"\n',
            encoding="utf-8",
        )
        (fix_dir / "metainfo.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<component type="desktop-application">\n'
            "  <id>vn.risotech.yard</id>\n"
            "  <metadata_license>CC0-1.0</metadata_license>\n"
            "  <project_license>GPL-3.0-or-later</project_license>\n"
            f"  <summary>{checks.FIXTURE_META_SUMMARY}</summary>\n"
            "  <description>\n"
            "    <p>YARD is a platform for building desktop applications with Rust and GPUI.\n"
            "    It provides engines that applications use to build their own features.</p>\n"
            "  </description>\n"
            '  <content_rating type="oars-1.1"/>\n'
            f'  <url type="homepage">{checks.FIXTURE_META_URL}</url>\n'
            "  <releases>\n"
            f'    <release version="0.1.0" date="{checks.FIXTURE_RELEASE_DATE}"/>\n'
            "  </releases>\n"
            "</component>\n",
            encoding="utf-8",
        )
        return source

    def test_prepare_fixture_copy_and_fixture_metainfo_verification(self):
        source = self.make_fake_fixture_source()
        info = checks.fixture_paths(source)
        self.assertEqual(info["product"]["version"], "0.1.0")
        self.assertTrue(info["icon_abs"].is_file())
        self.assertTrue(info["metainfo_abs"].is_file())
        self.assertTrue(info["license_abs"].is_file())

        cfg_v2, prod_v2, icon_v2, meta_v2, lic_v2 = checks.prepare_fixture_copy(
            source, self.root / "fix-v2", version_override="0.1.1", include_network=True,
        )
        self.assertEqual(prod_v2["version"], "0.1.1")
        self.assertTrue(prod_v2["release"]["linux"]["network"])
        self.assertTrue(cfg_v2.is_file())
        self.assertTrue(icon_v2.is_file())
        self.assertTrue(meta_v2.is_file())
        self.assertTrue(lic_v2.is_file())

        rendered_fixture_meta = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<component type="desktop-application">\n'
            "  <id>vn.risotech.yard</id>\n"
            "  <metadata_license>CC0-1.0</metadata_license>\n"
            "  <project_license>GPL-3.0-or-later</project_license>\n"
            "  <name>yard</name>\n"
            f"  <summary>{checks.FIXTURE_META_SUMMARY}</summary>\n"
            "  <description>\n"
            "    <p>YARD is a platform for building desktop applications with Rust and GPUI.\n"
            "    It provides engines that applications use to build their own features.</p>\n"
            "  </description>\n"
            '  <launchable type="desktop-id">vn.risotech.yard.desktop</launchable>\n'
            '  <content_rating type="oars-1.1"/>\n'
            f'  <url type="homepage">{checks.FIXTURE_META_URL}</url>\n'
            "  <releases>\n"
            f'    <release version="0.1.0" date="{checks.FIXTURE_RELEASE_DATE}"/>\n'
            "  </releases>\n"
            "</component>\n"
        )
        checks.verify_metainfo_xml(
            rendered_fixture_meta,
            expected_id="vn.risotech.yard",
            expected_name="yard",
            expected_version="0.1.0",
            **checks.FIXTURE_METAINFO_EXPECTATIONS,
        )

    def test_extract_rpm_archive_bsdtar_and_docker_fallbacks(self):
        rpm_path = self.root / "sample.rpm"
        rpm_path.write_bytes(b"rpm")

        # 1. Primary bsdtar path succeeds.
        ext1 = self.root / "rpm-ext-bsdtar"
        def bsdtar_ok(cmd, **_kw):
            self.assertEqual(cmd[0], "/usr/bin/bsdtar")
            (Path(cmd[-1]) / "usr/bin").mkdir(parents=True, exist_ok=True)
            (Path(cmd[-1]) / "usr/bin/yard").write_bytes(b"\x7fELF")
            return 0, "", ""

        used = checks.extract_rpm_archive(
            rpm_path,
            ext1,
            runner=bsdtar_ok,
            which=lambda name: "/usr/bin/bsdtar" if name == "bsdtar" else None,
        )
        self.assertEqual(used, "bsdtar")
        self.assertTrue((ext1 / "usr/bin/yard").is_file())

        # 2. Falls back to docker fedora:latest if bsdtar fails and rpm2archive is absent.
        ext2 = self.root / "rpm-ext-docker"
        calls = []
        def fallback_runner(cmd, **_kw):
            calls.append(cmd[0])
            if cmd[0].endswith("bsdtar"):
                return 1, "", "unsupported compression"
            if cmd[0].endswith("docker"):
                (ext2 / "usr/bin").mkdir(parents=True, exist_ok=True)
                (ext2 / "usr/bin/yard").write_bytes(b"\x7fELF")
                return 0, "", ""
            return 1, "", "unexpected"

        used2 = checks.extract_rpm_archive(
            rpm_path,
            ext2,
            runner=fallback_runner,
            which=lambda name: f"/usr/bin/{name}" if name in ("bsdtar", "docker") else None,
        )
        self.assertEqual(used2, f"docker:{checks.FEDORA_CONTAINER_IMAGE}")
        self.assertEqual(calls, ["/usr/bin/bsdtar", "/usr/bin/docker"])

        # 3. Fails clearly when no extraction tool exists.
        with self.assertRaisesRegex(AssertionError, "No RPM extraction tool"):
            checks.extract_rpm_archive(rpm_path, self.root / "rpm-ext-none", which=lambda _n: None)

    def test_debian_slim_dpkg_doc_exclude_removal_and_recording(self):
        import subprocess as _subprocess

        script = checks.build_container_lifecycle_script("deb")
        self.assertIn(checks.build_dpkg_doc_exclude_snippet(), script)
        self.assertIn("/etc/dpkg/dpkg.cfg.d", script)
        self.assertIn("path-exclude", script)
        self.assertIn("dpkg-doc-excludes-removed.txt", script)
        for notice in checks.NOTICES:
            self.assertIn(notice, script)

        # Execute the real shell snippet against realistic debian:stable-slim
        # `/etc/dpkg/dpkg.cfg.d/docker` content (dpkg.cfg(5) option whitespace value)
        # plus alternate syntaxes (`=`, `--path-exclude=`, quotes, only-line file)
        # and lines/files that must stay untouched.
        docker_cfg_content = (
            "path-exclude /usr/share/doc/*\n"
            "# we need to keep copyright files for legal reasons\n"
            "path-include /usr/share/doc/*/copyright\n"
            "path-exclude /usr/share/man/*\n"
            "path-exclude /usr/share/groff/*\n"
            "path-exclude /usr/share/info/*\n"
            "# lintian stuff is small, but really unnecessary\n"
            "path-exclude /usr/share/lintian/*\n"
            "path-exclude /usr/share/linda/*\n"
            "path-exclude /usr/share/locale/*\n"
            "path-include /usr/share/locale/locale.alias\n"
            "path-exclude /usr/share/doc-base/*\n"
        )
        alt_syntax_content = (
            "# path-exclude /usr/share/doc/*\n"
            "path-exclude=/usr/share/doc/*\n"
            "path-exclude = /usr/share/doc/yard/*\n"
            "--path-exclude=/usr/share/doc/*\n"
            "--path-exclude /usr/share/doc\n"
            'path-exclude "/usr/share/doc/*"\n'
            "path-include=/usr/share/doc/*/copyright\n"
            "--path-include=/usr/share/doc/*/copyright\n"
            "path-exclude=/usr/share/man/*\n"
            "path-exclude=/usr/share/doc-base/*\n"
        )
        untouched_content = (
            "# only non-doc excludes and doc include without doc exclude\n"
            "path-exclude /usr/share/man/*\n"
            "path-exclude /usr/share/locale/*\n"
            "path-include /usr/share/locale/locale.alias\n"
            "path-include /usr/share/doc/*/copyright\n"
            "path-exclude /usr/share/doc-base/*\n"
        )

        for shell in ("sh", "bash"):
            with self.subTest(shell=shell):
                dpkg_dir = self.root / f"fake-dpkg-{shell}"
                cfg_d = dpkg_dir / "dpkg.cfg.d"
                out_dir = self.root / f"fake-dpkg-out-{shell}"
                cfg_d.mkdir(parents=True)
                out_dir.mkdir(parents=True)

                docker_cfg = cfg_d / "docker"
                alt_cfg = cfg_d / "10-alt"
                only_doc_cfg = cfg_d / "20-only-doc"
                untouched_cfg = cfg_d / "30-untouched"
                docker_cfg.write_text(docker_cfg_content, encoding="utf-8")
                alt_cfg.write_text(alt_syntax_content, encoding="utf-8")
                only_doc_cfg.write_text("path-exclude /usr/share/doc/*\n", encoding="utf-8")
                untouched_cfg.write_text(untouched_content, encoding="utf-8")

                snippet = "set -eu\n" + checks.build_dpkg_doc_exclude_snippet(
                    dpkg_dir=str(dpkg_dir), out_dir=str(out_dir),
                )
                proc = _subprocess.run([shell, "-c", snippet], text=True, capture_output=True)
                self.assertEqual(proc.returncode, 0, f"{shell} failed:\nstdout={proc.stdout}\nstderr={proc.stderr}")

                docker_after = docker_cfg.read_text(encoding="utf-8")
                self.assertNotIn("path-exclude /usr/share/doc/*", docker_after)
                self.assertNotIn("path-include /usr/share/doc/*/copyright", docker_after)
                for must_stay in (
                    "# we need to keep copyright files for legal reasons",
                    "path-exclude /usr/share/man/*",
                    "path-exclude /usr/share/groff/*",
                    "path-exclude /usr/share/info/*",
                    "# lintian stuff is small, but really unnecessary",
                    "path-exclude /usr/share/lintian/*",
                    "path-exclude /usr/share/linda/*",
                    "path-exclude /usr/share/locale/*",
                    "path-include /usr/share/locale/locale.alias",
                    "path-exclude /usr/share/doc-base/*",
                ):
                    self.assertIn(must_stay, docker_after)

                alt_after = alt_cfg.read_text(encoding="utf-8")
                self.assertEqual(
                    alt_after,
                    "# path-exclude /usr/share/doc/*\n"
                    "path-exclude=/usr/share/man/*\n"
                    "path-exclude=/usr/share/doc-base/*\n",
                )

                # File containing only a /usr/share/doc exclude becomes empty without tripping set -e.
                self.assertEqual(only_doc_cfg.read_text(encoding="utf-8"), "")
                # Untouched file keeps exact contents.
                self.assertEqual(untouched_cfg.read_text(encoding="utf-8"), untouched_content)

                removed_files = [
                    line.strip()
                    for line in (out_dir / "dpkg-doc-excludes-removed.txt").read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
                self.assertEqual(
                    sorted(removed_files),
                    sorted([str(docker_cfg), str(alt_cfg), str(only_doc_cfg)]),
                )
                recorded_lines = (out_dir / "dpkg-doc-excludes.txt").read_text(encoding="utf-8")
                self.assertIn(f"{docker_cfg}:1:path-exclude /usr/share/doc/*", recorded_lines)
                self.assertIn(f"{docker_cfg}:3:path-include /usr/share/doc/*/copyright", recorded_lines)
                self.assertIn(f"{alt_cfg}:4:--path-exclude=/usr/share/doc/*", recorded_lines)
                self.assertIn(f"{only_doc_cfg}:1:path-exclude /usr/share/doc/*", recorded_lines)
                self.assertNotIn("30-untouched", recorded_lines)
                self.assertNotIn("/usr/share/man", recorded_lines)
                self.assertNotIn("/usr/share/locale", recorded_lines)
                self.assertNotIn("/usr/share/doc-base", recorded_lines)

        # Verify verify_container_lifecycle_outputs records removed files, rules, and evidence.
        out_dir = self.root / "deb-slim-out"
        out_dir.mkdir(parents=True)
        (out_dir / "dpkg-doc-excludes.txt").write_text(
            "/etc/dpkg/dpkg.cfg.d/docker:1:path-exclude /usr/share/doc/*\n"
            "/etc/dpkg/dpkg.cfg.d/docker:3:path-include /usr/share/doc/*/copyright\n",
            encoding="utf-8",
        )
        (out_dir / "dpkg-doc-excludes-removed.txt").write_text(
            "/etc/dpkg/dpkg.cfg.d/docker\n", encoding="utf-8",
        )
        seed_root_refusal(out_dir)
        (out_dir / "v1-installed-version.txt").write_text("0.1.0\n", encoding="utf-8")
        (out_dir / "v1-ldd.txt").write_text("\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6\n", encoding="utf-8")
        v1_rows = [
            {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"},
            {"kind": "group-start", "t": 2, "id": 1, "name": "window-open", "fields": {}},
        ]
        (out_dir / "v1-declared-deps-lifecycle.jsonl").write_text(jsonl(v1_rows), encoding="utf-8")
        (out_dir / "v2-installed-version.txt").write_text("0.1.1\n", encoding="utf-8")
        v2_rows = [{"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.1", "os": "linux"}]
        (out_dir / "v2-upgraded-lifecycle.jsonl").write_text(jsonl(v2_rows), encoding="utf-8")
        (out_dir / "post-remove-status.txt").write_text("not-installed\n", encoding="utf-8")
        (out_dir / "post-remove-verified.txt").write_text("all-files-gone\n", encoding="utf-8")

        product = {"name": "yard", "version": "0.1.0", "identifier": "vn.risotech.yard"}
        ev, summary, artifacts = checks.verify_container_lifecycle_outputs(
            out_dir, fmt="deb", product=product, v1_version="0.1.0", v2_version="0.1.1",
        )
        self.assertEqual(summary["dpkg_doc_excludes_removed"], ["/etc/dpkg/dpkg.cfg.d/docker"])
        self.assertEqual(
            summary["dpkg_doc_excludes_removed_lines"],
            [
                "/etc/dpkg/dpkg.cfg.d/docker:1:path-exclude /usr/share/doc/*",
                "/etc/dpkg/dpkg.cfg.d/docker:3:path-include /usr/share/doc/*/copyright",
            ],
        )
        self.assertIn("dpkg-doc-excludes.txt", artifacts)
        self.assertTrue(
            any(
                "path-exclude" in line
                and "/etc/dpkg/dpkg.cfg.d/docker" in line
                and "path-exclude /usr/share/doc/*" in line
                for line in ev
            )
        )

    def test_fedora_dnf_nodocs_removal_and_recording(self):
        import subprocess as _subprocess

        script = checks.build_container_lifecycle_script("rpm")
        self.assertIn(checks.build_dnf_nodocs_snippet(), script)
        self.assertIn("/etc/dnf/dnf.conf", script)
        self.assertIn("dnf-nodocs-removed.txt", script)

        dnf_conf_content = (
            "# see `man dnf.conf` for defaults and possible options\n"
            "\n"
            "[main]\n"
            "gpgcheck=True\n"
            "installonly_limit=3\n"
            "clean_requirements_on_remove=True\n"
            "best=False\n"
            "skip_if_unavailable=True\n"
            "tsflags=nodocs\n"
        )
        multi_flag_dropin = (
            "[main]\n"
            "# tsflags=nodocs\n"
            "tsflags=nodocs,nocrypto\n"
            "tsflags = test, nodocs, justdb\n"
            "tsflags=notnodocs\n"
            "tsflags=nodocs2\n"
        )
        untouched_dropin = (
            "[main]\n"
            "# tsflags=nodocs\n"
            "tsflags=nocrypto\n"
        )

        for shell in ("sh", "bash"):
            with self.subTest(shell=shell):
                dnf_dir = self.root / f"fake-dnf-{shell}"
                etc_dropin = dnf_dir / "libdnf5.conf.d"
                share_dropin = self.root / f"fake-share-dnf5-{shell}"
                out_dir = self.root / f"fake-dnf-out-{shell}"
                etc_dropin.mkdir(parents=True)
                share_dropin.mkdir(parents=True)
                out_dir.mkdir(parents=True)

                dnf_conf = dnf_dir / "dnf.conf"
                multi_conf = etc_dropin / "10-multi.conf"
                untouched_conf = etc_dropin / "20-untouched.conf"
                only_nodocs_conf = share_dropin / "99-container.conf"

                dnf_conf.write_text(dnf_conf_content, encoding="utf-8")
                multi_conf.write_text(multi_flag_dropin, encoding="utf-8")
                untouched_conf.write_text(untouched_dropin, encoding="utf-8")
                only_nodocs_conf.write_text("tsflags=nodocs\n", encoding="utf-8")

                snippet = "set -eu\n" + checks.build_dnf_nodocs_snippet(
                    dnf_dir=str(dnf_dir),
                    share_dnf5_dir=str(share_dropin),
                    out_dir=str(out_dir),
                )
                proc = _subprocess.run([shell, "-c", snippet], text=True, capture_output=True)
                self.assertEqual(proc.returncode, 0, f"{shell} failed:\nstdout={proc.stdout}\nstderr={proc.stderr}")

                dnf_after = dnf_conf.read_text(encoding="utf-8")
                self.assertNotIn("tsflags=nodocs", dnf_after)
                for must_stay in (
                    "[main]",
                    "gpgcheck=True",
                    "installonly_limit=3",
                    "clean_requirements_on_remove=True",
                    "best=False",
                    "skip_if_unavailable=True",
                ):
                    self.assertIn(must_stay, dnf_after)

                multi_after = multi_conf.read_text(encoding="utf-8")
                self.assertEqual(
                    multi_after,
                    "[main]\n"
                    "# tsflags=nodocs\n"
                    "tsflags=nocrypto\n"
                    "tsflags =test,justdb\n"
                    "tsflags=notnodocs\n"
                    "tsflags=nodocs2\n",
                )
                self.assertEqual(untouched_conf.read_text(encoding="utf-8"), untouched_dropin)
                self.assertEqual(only_nodocs_conf.read_text(encoding="utf-8"), "")

                removed_files = [
                    line.strip()
                    for line in (out_dir / "dnf-nodocs-removed.txt").read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
                self.assertEqual(
                    sorted(removed_files),
                    sorted([str(dnf_conf), str(multi_conf), str(only_nodocs_conf)]),
                )
                recorded = (out_dir / "dnf-nodocs.txt").read_text(encoding="utf-8")
                self.assertIn(f"{dnf_conf}:9:tsflags=nodocs", recorded)
                self.assertIn(f"{multi_conf}:3:tsflags=nodocs,nocrypto", recorded)
                self.assertIn(f"{only_nodocs_conf}:1:tsflags=nodocs", recorded)
                self.assertNotIn("20-untouched.conf", recorded)

        # Verify verify_container_lifecycle_outputs records Fedora nodocs removal.
        out_dir = self.root / "rpm-nodocs-out"
        out_dir.mkdir(parents=True)
        (out_dir / "dnf-nodocs.txt").write_text(
            "/etc/dnf/dnf.conf:9:tsflags=nodocs\n", encoding="utf-8",
        )
        (out_dir / "dnf-nodocs-removed.txt").write_text(
            "/etc/dnf/dnf.conf\n", encoding="utf-8",
        )
        seed_root_refusal(out_dir)
        (out_dir / "v1-installed-version.txt").write_text("0.1.0\n", encoding="utf-8")
        (out_dir / "v1-ldd.txt").write_text("\tlibc.so.6 => /lib64/libc.so.6\n", encoding="utf-8")
        v1_rows = [
            {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"},
            {"kind": "group-start", "t": 2, "id": 1, "name": "window-open", "fields": {}},
        ]
        (out_dir / "v1-declared-deps-lifecycle.jsonl").write_text(jsonl(v1_rows), encoding="utf-8")
        (out_dir / "v2-installed-version.txt").write_text("0.1.1\n", encoding="utf-8")
        v2_rows = [{"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.1", "os": "linux"}]
        (out_dir / "v2-upgraded-lifecycle.jsonl").write_text(jsonl(v2_rows), encoding="utf-8")
        (out_dir / "post-remove-status.txt").write_text("not-installed\n", encoding="utf-8")
        (out_dir / "post-remove-verified.txt").write_text("all-files-gone\n", encoding="utf-8")

        product = {"name": "yard", "version": "0.1.0", "identifier": "vn.risotech.yard"}
        ev, summary, artifacts = checks.verify_container_lifecycle_outputs(
            out_dir, fmt="rpm", product=product, v1_version="0.1.0", v2_version="0.1.1",
        )
        self.assertEqual(summary["dnf_nodocs_removed"], ["/etc/dnf/dnf.conf"])
        self.assertEqual(summary["dnf_nodocs_removed_lines"], ["/etc/dnf/dnf.conf:9:tsflags=nodocs"])
        self.assertIn("dnf-nodocs.txt", artifacts)
        self.assertTrue(
            any("tsflags=nodocs" in line and "/etc/dnf/dnf.conf" in line for line in ev)
        )

    def test_flatpak_build_run_fails_fast_when_eu_strip_missing(self):
        source = self.make_fake_fixture_source()
        results = self.root / "results-eu-strip"
        work_dir = self.root / "work-eu-strip"
        results.mkdir()
        work_dir.mkdir()
        with patch.object(
            checks.shutil,
            "which",
            side_effect=lambda name: None if name == "eu-strip" else f"/usr/bin/{name}",
        ), patch.object(checks, "cleanup_flatpak_app", return_value=["cleaned"]):
            info = checks.run_flatpak_build_run_case(source, results, self.root / "target", work_dir)
        self.assertFalse(info["installed"])
        res = (results / "flatpak-build-run/result.txt").read_text(encoding="utf-8")
        self.assertTrue(res.startswith("FAIL\n"))
        self.assertIn("eu-strip", res)
        self.assertIn("elfutils", res)

    def test_exported_flatpak_desktop_and_mime_verification(self):
        exports = self.root / "exports/share"
        (exports / "applications").mkdir(parents=True)
        (exports / "mime/packages").mkdir(parents=True)
        desktop = exports / "applications/vn.risotech.yard.desktop"
        desktop.write_text(
            "[Desktop Entry]\n"
            "Version=1.0\n"
            "Type=Application\n"
            "Name=yard\n"
            "Exec=/usr/bin/flatpak run --branch=master --arch=x86_64 --command=yard --file-forwarding vn.risotech.yard @@u %U @@\n"
            "MimeType=x-scheme-handler/yard;application/x-yard-fixture-note;\n"
            "X-Flatpak=vn.risotech.yard\n\n"
            "[Desktop Action extra]\n"
            "Name=Extra\n",
            encoding="utf-8",
        )
        mime = exports / "mime/packages/vn.risotech.yard.xml"
        mime.write_text(
            '<?xml version="1.0"?>\n'
            '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
            '  <mime-type type="application/x-yard-fixture-note">\n'
            '    <glob pattern="*.yardnote"/>\n'
            "  </mime-type>\n"
            "</mime-info>\n",
            encoding="utf-8",
        )
        note, d_text, m_text = checks.verify_exported_flatpak_desktop_and_mime(
            exports, identifier="vn.risotech.yard", url_scheme="yard",
        )
        self.assertIn("application/x-yard-fixture-note", note)
        self.assertIn("--file-forwarding", d_text)
        self.assertIn("*.yardnote", m_text)

        # Reject missing MimeType entry.
        desktop.write_text(d_text.replace("application/x-yard-fixture-note;", ""), encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "application/x-yard-fixture-note"):
            checks.verify_exported_flatpak_desktop_and_mime(
                exports, identifier="vn.risotech.yard", url_scheme="yard",
            )

    def test_flatpak_file_association_and_open_uri_portal_verification(self):
        fa_trace = jsonl([
            {"kind": "run-start", "name": "yard", "version": "0.1.0", "os": "linux"},
            {"kind": "group-start", "id": 1, "name": "window-open", "fields": {}},
            {"kind": "group-start", "id": 2, "name": "instance-request", "fields": {}},
            {"kind": "line", "group": 2, "level": "DEBUG", "message": "received", "fields": {"urls": 0, "paths": 1}},
            {"kind": "group-start", "id": 3, "name": "files-open", "fields": {"count": 1}},
            {"kind": "group-start", "id": 4, "name": "file-open", "fields": {}},
            {"kind": "line", "group": 4, "level": "INFO", "message": "refused", "fields": {"reason": "no handler"}},
        ])
        doc_dbus = (
            "method call time=1.0 sender=:1.42 -> destination=org.freedesktop.portal.Documents "
            "serial=7 path=/org/freedesktop/portal/documents; "
            "interface=org.freedesktop.portal.Documents; member=AddFull\n"
            '   string "vn.risotech.yard"\n'
        )
        note = checks.verify_flatpak_file_association_evidence(
            fa_trace, "", doc_dbus,
            host_forbidden_markers=("yard-host-secret-8472", "/host/yard-host-secret-8472/sample.yardnote"),
        )
        self.assertIn("AddFull", note)

        # Reject host path leak into logs.
        with self.assertRaisesRegex(AssertionError, "yard-host-secret-8472"):
            checks.verify_flatpak_file_association_evidence(
                fa_trace, "2026-12-14 INFO [yard] /host/yard-host-secret-8472/sample.yardnote\n", doc_dbus,
                host_forbidden_markers=("yard-host-secret-8472",),
            )

        # Reject missing Documents portal call.
        with self.assertRaisesRegex(AssertionError, "org.freedesktop.portal.Documents"):
            checks.verify_flatpak_file_association_evidence(
                fa_trace, "", "", host_forbidden_markers=("yard-host-secret-8472",),
            )

        # OpenURI OpenDirectory happy path + inode check.
        ou_trace = jsonl([
            {"kind": "run-start", "name": "yard", "version": "0.1.0", "os": "linux"},
            {"kind": "group-start", "id": 1, "name": "toast-show", "fields": {"kind": "warning"}},
            {"kind": "group-start", "id": 2, "name": "toast-action", "fields": {"kind": "warning"}},
            {"kind": "group-start", "id": 3, "name": "external-open", "fields": {"extension": "yard", "kind": "reveal"}},
            {"kind": "line", "group": 3, "level": "DEBUG", "message": "handed off", "fields": {}},
        ])
        ou_dbus = (
            "method call time=2.0 sender=:1.50 -> destination=org.freedesktop.portal.Desktop "
            "serial=11 path=/org/freedesktop/portal/desktop; "
            "interface=org.freedesktop.portal.OpenURI; member=OpenDirectory\n"
            '   string ""\n'
            "   file descriptor\n"
            "         inode: 54321\n"
            "         type: directory\n"
        )
        method, ou_note = checks.verify_flatpak_open_uri_evidence(ou_trace, "", ou_dbus, data_dir_inode=54321)
        self.assertEqual(method, "OpenDirectory")
        self.assertIn("OpenDirectory", ou_note)
        self.assertIn("54321", ou_note)

        error = PORTAL_ERROR_MESSAGE
        target = PORTAL_ERROR_TARGET
        error_line = jsonl([dict(kind="line", level="ERROR", target=target, message=error)])
        trace = ou_trace + error_line
        diag = f"time ERROR [{target}] {error}\n"
        fallback = ou_dbus.replace("OpenDirectory", "OpenFile")
        verify = checks.verify_flatpak_open_uri_evidence
        method, note = verify(trace, diag, fallback, data_dir_inode=54321)
        self.assertEqual(method, "OpenFile")
        self.assertIn("OpenFile fallback", note)
        self.assertIn("[YARD#219](https://github.com/Riso-platform-factory/YARD/issues/219)", note)
        for traffic in (
            ou_dbus, ou_dbus.replace("OpenDirectory", "OpenURI"), "",
            fallback.replace("type: directory", "type: file"),
            fallback.replace("type: directory", ""),
            fallback.replace("54321", "12345"),
            fallback.replace("inode: 54321", ""),
        ):
            with self.subTest(traffic=traffic), self.assertRaises(AssertionError):
                verify(trace, diag, traffic, data_dir_inode=54321)
        with self.assertRaisesRegex(AssertionError, "inode"):
            verify(trace, diag, fallback)

        for reason, lifecycle, diagnostic in (
            ("missing trace error", ou_trace, diag),
            ("missing diagnostic", trace, ""),
            ("duplicate trace error", trace + error_line, diag),
            ("duplicate diagnostic", trace, diag * 2),
            ("before reveal", error_line + ou_trace, diag),
            ("wrong handoff group", trace.replace('"group": 3', '"group": 2'), diag),
            ("wrong target", trace.replace(target, "other"), diag.replace(target, "other")),
            ("wrong message", trace.replace(error, error + "."), diag.replace(error, error + ".")),
            ("extra trace error", trace + error_line.replace(target, "other"), diag),
            ("extra diagnostic", trace, diag + diag.replace(target, "other")),
        ):
            with self.subTest(reason=reason), self.assertRaises(AssertionError):
                verify(lifecycle, diagnostic, fallback, data_dir_inode=54321)

        # Reject wrong inode.
        with self.assertRaisesRegex(AssertionError, "inode"):
            checks.verify_flatpak_open_uri_evidence(ou_trace, "", ou_dbus, data_dir_inode=99999)

        # Reject missing OpenURI call.
        with self.assertRaisesRegex(AssertionError, "org.freedesktop.portal.OpenURI"):
            checks.verify_flatpak_open_uri_evidence(ou_trace, "", "")

    def test_flatpak_portals_fails_cleanly_when_not_installed(self):
        source = self.make_fake_fixture_source()
        results = self.root / "results-portals-skip"
        results.mkdir()
        checks.run_flatpak_portals_case(source, results, self.root / "work", build_info={"installed": False})
        res = (results / "flatpak-portals/result.txt").read_text(encoding="utf-8")
        self.assertTrue(res.startswith("FAIL\n"))
        self.assertIn("did not install", res)

    def test_flatpak_portals_proceeds_past_backcompat_x11_permissions(self):
        source = self.make_fake_fixture_source()
        results = self.root / "results-portals-backcompat"
        results.mkdir()
        perm_output = "[Context]\nshared=ipc;\nsockets=x11;wayland;fallback-x11;\ndevices=dri;\n"

        def fake_which(name):
            return {"flatpak": "/usr/bin/flatpak", "xdotool": "/usr/bin/xdotool", "gdbus": "/usr/bin/gdbus"}.get(name)

        def fake_run(cmd, **_kwargs):
            if cmd[:4] == ["/usr/bin/flatpak", "info", "--user", "--show-permissions"]:
                return (0, perm_output, "")
            if cmd[0] == "/usr/bin/gdbus":
                return (1, "", "stop-after-permissions-check")
            raise AssertionError(f"Unexpected command: {cmd!r}")

        with patch.object(checks.shutil, "which", side_effect=fake_which), \
                patch.object(checks, "_run_cmd", side_effect=fake_run), \
                patch.object(checks, "_stop_flatpak_process"):
            checks.run_flatpak_portals_case(
                source, results, self.root / "work", build_info={"installed": True},
            )

        checks_txt = (results / "flatpak-portals/checks.txt").read_text(encoding="utf-8")
        self.assertIn("accepted 'x11' alongside 'fallback-x11'", checks_txt)
        self.assertIn("option_socket_cb", checks_txt)
        self.assertIn("stop-after-permissions-check", checks_txt)
        self.assertNotIn("sockets mismatch", checks_txt)

    def test_close_flatpak_app_like_user_clean_exit_and_run_end(self):
        class FakeProc:
            def __init__(self, exit_on_poll):
                self.exit_on_poll = exit_on_poll
                self.polls = 0
                self.returncode = None
                self.waits = []

            def poll(self):
                self.polls += 1
                if self.polls >= self.exit_on_poll:
                    self.returncode = 0
                return self.returncode

            def wait(self, timeout=None):
                self.waits.append(timeout)
                return self.returncode

        # Process exits on poll 2; run-end arrives on poll 3 (while an unrelated message
        # containing the string "run-end" is ignored).
        lifecycle = self.root / "close-clean-lifecycle.jsonl"
        lifecycle.write_text(
            jsonl([
                {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"},
                {"kind": "line", "t": 2, "group": 1, "level": "INFO", "message": "not a run-end record"},
            ]),
            encoding="utf-8",
        )
        now = [100.0]
        cmds = []
        stopped = []

        def fake_runner(cmd, **kw):
            cmds.append((cmd, kw.get("timeout")))
            return 0, "", ""

        def fake_sleep(dt):
            now[0] += dt
            if now[0] >= 100.4:
                with lifecycle.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"kind": "run-end", "t": 50}) + "\n")

        proc = FakeProc(exit_on_poll=2)
        ok, note = checks.close_flatpak_app_like_user(
            proc,
            "vn.risotech.yard",
            "8388609",
            lifecycle,
            timeout=5.0,
            poll_interval=0.2,
            xdotool_bin="/usr/bin/xdotool",
            runner=fake_runner,
            stop_process=lambda p, ident: stopped.append((p, ident)),
            monotonic=lambda: now[0],
            sleep=fake_sleep,
        )
        self.assertTrue(ok, note)
        self.assertIn("ctrl+q", note)
        self.assertIn("run-end", note)
        self.assertEqual(
            cmds,
            [(["/usr/bin/xdotool", "windowactivate", "--sync", "8388609", "key", "--clearmodifiers", "ctrl+q"], 6)],
        )
        self.assertEqual(stopped, [])
        self.assertEqual(proc.waits, [])

        # Reverse order: run-end already present before process exits on a later poll.
        lifecycle2 = self.root / "close-clean-reverse.jsonl"
        lifecycle2.write_text(
            jsonl([
                {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"},
                {"kind": "run-end", "t": 20},
            ]),
            encoding="utf-8",
        )
        now2 = [200.0]
        cmds2 = []
        stopped2 = []
        proc2 = FakeProc(exit_on_poll=3)
        ok2, note2 = checks.close_flatpak_app_like_user(
            proc2,
            "vn.risotech.yard",
            "8388610",
            lifecycle2,
            timeout=5.0,
            poll_interval=0.2,
            runner=lambda cmd, **_kw: (cmds2.append(cmd) or (0, "", "")),
            which=lambda name: "/usr/bin/xdotool" if name == "xdotool" else None,
            stop_process=lambda p, ident: stopped2.append((p, ident)),
            monotonic=lambda: now2[0],
            sleep=lambda dt: now2.__setitem__(0, now2[0] + dt),
        )
        self.assertTrue(ok2, note2)
        self.assertEqual(
            cmds2,
            [["/usr/bin/xdotool", "windowactivate", "--sync", "8388610", "key", "--clearmodifiers", "ctrl+q"]],
        )
        self.assertEqual(stopped2, [])

    def test_close_flatpak_app_like_user_timeout_and_error_fallbacks(self):
        class StuckProc:
            def __init__(self, *, exit_on_wait=False):
                self.returncode = None
                self.exit_on_wait = exit_on_wait
                self.waits = []

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                self.waits.append(timeout)
                if self.exit_on_wait:
                    self.returncode = 0
                    return 0
                raise checks.subprocess.TimeoutExpired(cmd=["flatpak"], timeout=timeout)

        # 1. Process never exits within bounded timeout -> falls back to windowclose + stop_process.
        lifecycle_stuck = self.root / "stuck-lifecycle.jsonl"
        lifecycle_stuck.write_text(
            jsonl([{"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"}]),
            encoding="utf-8",
        )
        now = [0.0]
        cmds = []
        stopped = []
        proc = StuckProc()
        ok, detail = checks.close_flatpak_app_like_user(
            proc,
            "vn.risotech.yard",
            "8388609",
            lifecycle_stuck,
            timeout=1.0,
            poll_interval=0.25,
            xdotool_bin="/usr/bin/xdotool",
            runner=lambda cmd, **_kw: (cmds.append(cmd) or (0, "", "")),
            stop_process=lambda p, ident: stopped.append((p, ident)),
            monotonic=lambda: now[0],
            sleep=lambda dt: now.__setitem__(0, now[0] + dt),
        )
        self.assertFalse(ok)
        self.assertIn("fell back to forced close", detail)
        self.assertIn("exited=False", detail)
        self.assertIn("run_end=False", detail)
        self.assertEqual(
            cmds,
            [
                ["/usr/bin/xdotool", "windowactivate", "--sync", "8388609", "key", "--clearmodifiers", "ctrl+q"],
                ["/usr/bin/xdotool", "windowclose", "8388609"],
            ],
        )
        self.assertEqual(proc.waits, [10])
        self.assertEqual(stopped, [(proc, "vn.risotech.yard")])
        self.assertGreaterEqual(now[0], 1.0)

        # 2. Process exits after ctrl+q, but trace never records run-end -> fails after timeout.
        class ExitedAfterQuitProc:
            def __init__(self):
                self.returncode = None
                self.calls = 0

            def poll(self):
                self.calls += 1
                if self.calls >= 2:
                    self.returncode = 0
                return self.returncode

            def wait(self, timeout=None):
                return self.returncode

        now2 = [0.0]
        cmds2 = []
        stopped2 = []
        proc2 = ExitedAfterQuitProc()
        ok2, detail2 = checks.close_flatpak_app_like_user(
            proc2,
            "vn.risotech.yard",
            "8388609",
            lifecycle_stuck,
            timeout=0.6,
            poll_interval=0.2,
            xdotool_bin="/usr/bin/xdotool",
            runner=lambda cmd, **_kw: (cmds2.append(cmd) or (0, "", "")),
            stop_process=lambda p, ident: stopped2.append((p, ident)),
            monotonic=lambda: now2[0],
            sleep=lambda dt: now2.__setitem__(0, now2[0] + dt),
        )
        self.assertFalse(ok2)
        self.assertIn("exited=True", detail2)
        self.assertIn("run_end=False", detail2)
        self.assertIn("fell back to forced close", detail2)
        # Process already exited, so windowclose is not called on a dead window.
        self.assertEqual(
            cmds2,
            [["/usr/bin/xdotool", "windowactivate", "--sync", "8388609", "key", "--clearmodifiers", "ctrl+q"]],
        )
        self.assertEqual(stopped2, [(proc2, "vn.risotech.yard")])

        # 3. xdotool ctrl+q itself fails -> immediate fallback to windowclose + stop_process.
        cmds3 = []
        stopped3 = []
        proc3 = StuckProc(exit_on_wait=True)
        ok3, detail3 = checks.close_flatpak_app_like_user(
            proc3,
            "vn.risotech.yard",
            "8388609",
            lifecycle_stuck,
            timeout=5.0,
            xdotool_bin="/usr/bin/xdotool",
            runner=lambda cmd, **_kw: (cmds3.append(cmd) or ((1, "", "cannot activate window") if "ctrl+q" in cmd else (0, "", ""))),
            stop_process=lambda p, ident: stopped3.append((p, ident)),
            monotonic=lambda: 0.0,
            sleep=lambda _dt: (_ for _ in ()).throw(AssertionError("should not wait when xdotool fails")),
        )
        self.assertFalse(ok3)
        self.assertIn("failed with exit 1", detail3)
        self.assertIn("cannot activate window", detail3)
        self.assertIn("fell back to forced close", detail3)
        self.assertEqual(
            cmds3,
            [
                ["/usr/bin/xdotool", "windowactivate", "--sync", "8388609", "key", "--clearmodifiers", "ctrl+q"],
                ["/usr/bin/xdotool", "windowclose", "8388609"],
            ],
        )
        self.assertEqual(stopped3, [(proc3, "vn.risotech.yard")])

        # 4. xdotool missing on PATH -> falls back to stop_process and reports failure.
        stopped4 = []
        proc4 = StuckProc()
        ok4, detail4 = checks.close_flatpak_app_like_user(
            proc4,
            "vn.risotech.yard",
            "8388609",
            lifecycle_stuck,
            which=lambda _name: None,
            stop_process=lambda p, ident: stopped4.append((p, ident)),
        )
        self.assertFalse(ok4)
        self.assertIn("xdotool not found on PATH", detail4)
        self.assertIn("fell back to forced close", detail4)
        self.assertEqual(stopped4, [(proc4, "vn.risotech.yard")])

        # 5. Process already exited early without run-end -> fails without invoking xdotool.
        early_proc = SimpleNamespace(returncode=139, poll=lambda: 139)
        stopped5 = []
        ok5, detail5 = checks.close_flatpak_app_like_user(
            early_proc,
            "vn.risotech.yard",
            "8388609",
            lifecycle_stuck,
            xdotool_bin="/usr/bin/xdotool",
            runner=lambda cmd, **_kw: (_ for _ in ()).throw(AssertionError(f"unexpected {cmd!r}")),
            stop_process=lambda p, ident: stopped5.append((p, ident)),
        )
        self.assertFalse(ok5)
        self.assertIn("exited early", detail5)
        self.assertIn("without trace run-end", detail5)

    def test_verify_flatpak_traces_still_reject_gpui_x11_window_errors(self):
        product = {"name": "yard", "version": "0.1.0", "identifier": "vn.risotech.yard"}
        logs_dir = self.root / "x11-err-home/.var/app/vn.risotech.yard/data/yard/logs"
        logs_dir.mkdir(parents=True)
        gpui_errors = [
            (
                "query-pointer",
                'X11 QueryPointer failed.: X11 error X11Error { error_kind: Window, error_code: 3, sequence: 302, bad_value: 8388609, minor_opcode: 0, major_opcode: 38, extension_name: None, request_name: Some("QueryPointer") }',
            ),
            (
                "net-wm-state",
                'X11: Failed to handle property notify: X11 GetProperty for _NET_WM_STATE failed.: X11 error X11Error { error_kind: Window, error_code: 3, sequence: 304, bad_value: 8388609, minor_opcode: 0, major_opcode: 20, extension_name: None, request_name: Some("GetProperty") }',
            ),
        ]
        for label, message in gpui_errors:
            with self.subTest(kind=label):
                run_trace = jsonl([
                    {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"},
                    {"kind": "group-start", "t": 2, "id": 1, "name": "window-open", "fields": {}},
                    {"kind": "group-start", "t": 3, "id": 2, "name": "app-running", "fields": {}},
                    {"kind": "line", "t": 4, "group": 2, "level": "ERROR", "target": "", "message": message, "fields": {}},
                    {"kind": "run-end", "t": 5},
                ])
                with self.assertRaisesRegex(AssertionError, "Unexpected ERROR"):
                    checks.verify_flatpak_run_trace(
                        run_trace, "", product=product, expected_logs_dir=logs_dir, update_url=None,
                    )

                portal_trace = jsonl([
                    {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"},
                    {"kind": "group-start", "t": 2, "id": 1, "name": "window-open", "fields": {}},
                    {"kind": "group-start", "t": 3, "id": 2, "name": "instance-request", "fields": {}},
                    {"kind": "line", "t": 4, "group": 2, "level": "DEBUG", "message": "received", "fields": {"urls": 0, "paths": 1}},
                    {"kind": "group-start", "t": 5, "id": 3, "name": "files-open", "fields": {"count": 1}},
                    {"kind": "group-start", "t": 6, "id": 4, "name": "file-open", "fields": {}},
                    {"kind": "line", "t": 7, "group": 4, "level": "INFO", "message": "refused", "fields": {"reason": "no handler"}},
                    {"kind": "line", "t": 8, "group": 2, "level": "ERROR", "target": "", "message": message, "fields": {}},
                    {"kind": "run-end", "t": 9},
                ])
                with self.assertRaisesRegex(AssertionError, "Unexpected ERROR"):
                    checks.verify_flatpak_file_association_evidence(
                        portal_trace, "", "", host_forbidden_markers=("secret",), require_documents_portal=False,
                    )

    def test_flatpak_build_run_uses_user_close_and_fails_on_fallback(self):
        perm_output = "[Context]\nshared=ipc;\nsockets=wayland;fallback-x11;\ndevices=dri;\n"
        for mode in ("clean", "fallback"):
            with self.subTest(mode=mode):
                source = self.make_fake_fixture_source()
                results = self.root / f"results-build-close-{mode}"
                work_dir = self.root / f"work-build-close-{mode}"
                work_dir.mkdir()
                manifest = work_dir / "vn.risotech.yard.json"
                manifest.write_text("{}", encoding="utf-8")
                fake_home = self.root / f"home-build-close-{mode}"
                logs_dir = fake_home / ".var/app/vn.risotech.yard/data/yard/logs"
                lifecycle_file = logs_dir / "lifecycle.jsonl"

                cmds = []
                stopped = []

                class FakeAppProc:
                    def __init__(self):
                        self.returncode = None

                    def poll(self):
                        return self.returncode

                    def wait(self, timeout=None):
                        if self.returncode is None:
                            raise checks.subprocess.TimeoutExpired(cmd=["flatpak"], timeout=timeout)
                        return self.returncode

                app_proc = FakeAppProc()

                def fake_popen(_cmd, **_kw):
                    logs_dir.mkdir(parents=True, exist_ok=True)
                    lifecycle_file.write_text(
                        jsonl([
                            {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"},
                            {"kind": "group-start", "t": 2, "id": 1, "name": "window-open", "fields": {}},
                            {"kind": "group-start", "t": 3, "id": 2, "name": "app-running", "fields": {}},
                        ]),
                        encoding="utf-8",
                    )
                    return app_proc

                def fake_run(cmd, **_kw):
                    cmds.append(cmd)
                    if cmd[0].endswith("flatpak") and "--show-permissions" in cmd:
                        return 0, perm_output, ""
                    if cmd[0].endswith("xdotool") and "ctrl+q" in cmd:
                        if mode == "clean":
                            with lifecycle_file.open("a", encoding="utf-8") as fh:
                                fh.write(json.dumps({"kind": "run-end", "t": 10}) + "\n")
                            app_proc.returncode = 0
                        return 0, "", ""
                    return 0, "", ""

                def fake_which(name):
                    if name == "import":
                        return None
                    return f"/usr/bin/{name}"

                def fake_stop(proc, ident):
                    if proc is not None and proc.poll() is None:
                        stopped.append(ident)
                        proc.returncode = -15

                now = [0.0]

                def fake_sleep(dt):
                    now[0] += max(dt, 1.0)

                with patch.object(checks, "cleanup_flatpak_app", return_value=["cleaned"]), \
                        patch.object(checks.shutil, "which", side_effect=fake_which), \
                        patch.object(checks, "_run_cmd", side_effect=fake_run), \
                        patch.object(checks, "verify_installed_flatpak_icons", return_value=(
                            ["icons ok"], {"files_share": [{"width": 512, "height": 512, "bytes": 123}]},
                        )), \
                        patch.object(checks, "flatpak_app_logs_dir", return_value=logs_dir), \
                        patch.object(checks, "find_flatpak_x11_window", return_value=("8388609", 'WM_NAME="yard"')), \
                        patch.object(checks.subprocess, "Popen", side_effect=fake_popen), \
                        patch.object(checks, "_stop_flatpak_process", side_effect=fake_stop), \
                        patch.object(checks, "FLATPAK_USER_CLOSE_TIMEOUT_SECONDS", 2.0), \
                        patch.object(checks.time, "monotonic", side_effect=lambda: now[0]), \
                        patch.object(checks.time, "sleep", side_effect=fake_sleep):
                    checks.run_flatpak_build_run_case(
                        source,
                        results,
                        self.root / "target",
                        work_dir,
                        generated={"product": checks.read_product_toml(source / checks.FIXTURE_REL_CONFIG),
                                   "manifest_path": manifest},
                    )

                res_text = (results / "flatpak-build-run/result.txt").read_text(encoding="utf-8")
                self.assertTrue(any("ctrl+q" in cmd and "windowactivate" in cmd for cmd in cmds), cmds)
                self.assertTrue((results / "flatpak-build-run/home/logs/lifecycle.jsonl").is_file())
                if mode == "clean":
                    self.assertTrue(res_text.startswith("PASS\n"), res_text)
                    self.assertFalse(any("windowclose" in cmd for cmd in cmds), cmds)
                    self.assertEqual(stopped, [])
                else:
                    self.assertTrue(res_text.startswith("FAIL\n"), res_text)
                    self.assertIn("fell back to forced close", res_text)
                    self.assertTrue(any("windowclose" in cmd for cmd in cmds), cmds)
                    self.assertEqual(stopped, ["vn.risotech.yard"])

    def test_flatpak_portals_reports_method_and_fails_on_forced_close(self):
        perm_output = "[Context]\nshared=ipc;\nsockets=wayland;fallback-x11;\ndevices=dri;\n"
        portal_introspect = (
            "interface org.freedesktop.portal.FileChooser {}\n"
            "interface org.freedesktop.portal.OpenURI {}\n"
        )
        doc_dbus_text = (
            "method call time=1.0 sender=:1.42 -> destination=org.freedesktop.portal.Documents "
            "serial=7 path=/org/freedesktop/portal/documents; "
            "interface=org.freedesktop.portal.Documents; member=AddFull\n"
            '   string "vn.risotech.yard"\n'
        )
        ou_dbus_text = (
            "method call time=2.0 sender=:1.50 -> destination=org.freedesktop.portal.Desktop "
            "serial=11 path=/org/freedesktop/portal/desktop; "
            "interface=org.freedesktop.portal.OpenURI; member=OpenDirectory\n"
            '   string ""\n'
        )
        desktop_text = (
            "[Desktop Entry]\n"
            "Version=1.0\n"
            "Type=Application\n"
            "Name=yard\n"
            "Exec=/usr/bin/flatpak run --file-forwarding vn.risotech.yard @@u %U @@\n"
            "MimeType=x-scheme-handler/yard;application/x-yard-fixture-note;\n"
        )
        mime_text = (
            '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
            '  <mime-type type="application/x-yard-fixture-note">\n'
            '    <glob pattern="*.yardnote"/>\n'
            "  </mime-type>\n"
            "</mime-info>\n"
        )

        for mode in ("clean", "open-file", "fa-fallback", "ou-fallback"):
            with self.subTest(mode=mode):
                source = self.make_fake_fixture_source()
                results = self.root / f"results-portals-close-{mode}"
                work_dir = self.root / f"work-portals-close-{mode}"
                work_dir.mkdir()
                fake_home = self.root / f"home-portals-close-{mode}"
                data_root = fake_home / ".var/app/vn.risotech.yard"
                logs_dir = data_root / "data/yard/logs"
                lifecycle_file = logs_dir / "lifecycle.jsonl"

                cmds = []
                stopped = []
                run_index = [0]
                current_proc = [None]

                class FakePortalProc:
                    def __init__(self, idx):
                        self.idx = idx
                        self.returncode = None

                    def poll(self):
                        return self.returncode

                    def wait(self, timeout=None):
                        if self.returncode is None:
                            raise checks.subprocess.TimeoutExpired(cmd=["flatpak"], timeout=timeout)
                        return self.returncode

                def fake_popen(_cmd, **_kw):
                    run_index[0] += 1
                    idx = run_index[0]
                    proc = FakePortalProc(idx)
                    current_proc[0] = proc
                    logs_dir.mkdir(parents=True, exist_ok=True)
                    if idx == 1:
                        lifecycle_file.write_text(
                            jsonl([
                                {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"},
                                {"kind": "group-start", "t": 2, "id": 1, "name": "window-open", "fields": {}},
                                {"kind": "group-start", "t": 3, "id": 2, "name": "app-running", "fields": {}},
                            ]),
                            encoding="utf-8",
                        )
                    else:
                        lifecycle_file.write_text(
                            jsonl([
                                {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "linux"},
                                {"kind": "group-start", "t": 2, "id": 1, "name": "toast-show", "fields": {"kind": "warning"}},
                                {"kind": "group-start", "t": 3, "id": 2, "name": "app-running", "fields": {}},
                            ]),
                            encoding="utf-8",
                        )
                    return proc

                def fake_start_dbus_monitor(log_path, _rules):
                    traffic = ou_dbus_text
                    if "file-assoc" in Path(log_path).name:
                        traffic = doc_dbus_text
                    elif mode == "open-file":
                        inode = checks.ctypes.c_int(logs_dir.parent.stat().st_ino).value
                        traffic = ou_dbus_text.replace("OpenDirectory", "OpenFile")
                        traffic += f"   file descriptor\n         inode: {inode}\n         type: directory\n"
                    Path(log_path).write_text(traffic, encoding="utf-8")
                    return None, None, None

                def fake_run(cmd, **_kw):
                    cmds.append(cmd)
                    if cmd[0].endswith("flatpak") and "--show-permissions" in cmd:
                        return 0, perm_output, ""
                    if cmd[0].endswith("gdbus"):
                        return 0, portal_introspect, ""
                    if cmd[0].endswith("gio") and cmd[1] == "info":
                        return 0, "  standard::content-type: application/x-yard-fixture-note\n", ""
                    if cmd[0].endswith("gio") and cmd[1] == "mime":
                        return 0, "Default application: vn.risotech.yard.desktop\n", ""
                    if cmd[0].endswith("gio") and cmd[1] == "open":
                        with lifecycle_file.open("a", encoding="utf-8") as fh:
                            fh.write(jsonl([
                                {"kind": "group-start", "t": 4, "id": 3, "name": "instance-request", "fields": {}},
                                {"kind": "line", "t": 5, "group": 3, "level": "DEBUG", "message": "received", "fields": {"urls": 0, "paths": 1}},
                                {"kind": "group-start", "t": 6, "id": 4, "name": "files-open", "fields": {"count": 1}},
                                {"kind": "group-start", "t": 7, "id": 5, "name": "file-open", "fields": {}},
                                {"kind": "line", "t": 8, "group": 5, "level": "INFO", "message": "refused", "fields": {"reason": "no handler"}},
                            ]))
                        return 0, "", ""
                    if cmd[0].endswith("xdotool") and "ctrl+shift+p" in cmd:
                        with lifecycle_file.open("a", encoding="utf-8") as fh:
                            fh.write(jsonl([
                                {"kind": "line", "t": 4, "group": 2, "level": "DEBUG", "message": "commands listed", "fields": {}},
                            ]))
                        return 0, "", ""
                    if cmd[0].endswith("xdotool") and "Return" in cmd:
                        with lifecycle_file.open("a", encoding="utf-8") as fh:
                            fh.write(jsonl([
                                {"kind": "group-start", "t": 5, "id": 3, "name": "toast-action", "fields": {"kind": "warning"}},
                                {"kind": "group-start", "t": 6, "id": 4, "name": "external-open", "fields": {"kind": "reveal"}},
                                {"kind": "line", "t": 7, "group": 4, "level": "DEBUG", "message": "handed off", "fields": {}},
                            ]))
                        return 0, "", ""
                    if cmd[0].endswith("xdotool") and "ctrl+q" in cmd:
                        idx = run_index[0]
                        should_hang = (idx == 1 and mode == "fa-fallback") or (idx == 2 and mode == "ou-fallback")
                        if not should_hang:
                            with lifecycle_file.open("a", encoding="utf-8") as fh:
                                if idx == 2 and mode == "open-file":
                                    fh.write(jsonl([dict(kind="line", level="ERROR", target=PORTAL_ERROR_TARGET,
                                                         message=PORTAL_ERROR_MESSAGE)]))
                                    (logs_dir / "yard.log").write_text(
                                        f"time ERROR [{PORTAL_ERROR_TARGET}] {PORTAL_ERROR_MESSAGE}\n", encoding="utf-8",
                                    )
                                fh.write(json.dumps({"kind": "run-end", "t": 20}) + "\n")
                            current_proc[0].returncode = 0
                        return 0, "", ""
                    return 0, "", ""

                def fake_which(name):
                    if name == "import":
                        return None
                    return f"/usr/bin/{name}"

                def fake_stop(proc, ident):
                    if proc is not None and proc.poll() is None:
                        stopped.append((proc.idx, ident))
                        proc.returncode = -15

                now = [0.0]

                def fake_sleep(dt):
                    now[0] += max(dt, 1.0)

                with patch.object(checks.shutil, "which", side_effect=fake_which), \
                        patch.object(checks, "_run_cmd", side_effect=fake_run), \
                        patch.object(checks, "verify_exported_flatpak_desktop_and_mime", return_value=("exported ok", desktop_text, mime_text)), \
                        patch.object(checks, "verify_flatpak_icons", return_value=("icons ok", [])), \
                        patch.object(checks, "flatpak_app_data_dir", return_value=data_root), \
                        patch.object(checks, "flatpak_app_logs_dir", return_value=logs_dir), \
                        patch.object(checks, "_start_dbus_monitor", side_effect=fake_start_dbus_monitor), \
                        patch.object(checks, "_stop_dbus_monitor"), \
                        patch.object(checks, "find_flatpak_x11_window", return_value=("12582913", 'WM_NAME="yard"')), \
                        patch.object(checks.subprocess, "Popen", side_effect=fake_popen), \
                        patch.object(checks, "_stop_flatpak_process", side_effect=fake_stop), \
                        patch.object(checks, "FLATPAK_USER_CLOSE_TIMEOUT_SECONDS", 2.0), \
                        patch.object(checks.time, "monotonic", side_effect=lambda: now[0]), \
                        patch.object(checks.time, "sleep", side_effect=fake_sleep):
                    checks.run_flatpak_portals_case(
                        source, results, work_dir, build_info={"installed": True},
                    )

                res_text = (results / "flatpak-portals/result.txt").read_text(encoding="utf-8")
                ctrl_q_cmds = [cmd for cmd in cmds if "ctrl+q" in cmd and "windowactivate" in cmd]
                windowclose_cmds = [cmd for cmd in cmds if "windowclose" in cmd]
                if mode in ("clean", "open-file"):
                    self.assertTrue(res_text.startswith("PASS\n"), res_text)
                    case_dir = results / "flatpak-portals"
                    summary = json.loads((case_dir / "portal-summary.json").read_text(encoding="utf-8"))
                    method = "OpenFile" if mode == "open-file" else "OpenDirectory"
                    self.assertEqual(summary["open_uri_method"], method)
                    self.assertEqual(summary["open_uri_open_directory_portal"], mode == "clean")
                    self.assertIn(f"org.freedesktop.portal.OpenURI.{method}", res_text)
                    self.assertEqual("YARD#219" in res_text, mode == "open-file")
                    if mode == "open-file":
                        report = SimpleNamespace(read_case=lambda name, _: dict(
                            case=name, status="PASS", detail=res_text.split("\n", 1)[1],
                        ))
                        [row] = report_mod.rows(report, {"cases": {"linux": ["flatpak-portals"]}}, "linux")
                        self.assertIn("OpenFile fallback", row["detail"][:800])
                        self.assertIn("https://github.com/Riso-platform-factory/YARD/issues/219)", row["detail"][:800])
                        for log in ("open-uri-lifecycle.jsonl", "open-uri-yard.log"):
                            self.assertIn(PORTAL_ERROR_MESSAGE, (case_dir / log).read_text(encoding="utf-8"))
                    self.assertEqual(len(ctrl_q_cmds), 2, cmds)
                    self.assertEqual(windowclose_cmds, [])
                    self.assertEqual(stopped, [])
                elif mode == "fa-fallback":
                    self.assertTrue(res_text.startswith("FAIL\n"), res_text)
                    self.assertIn("File-association Flatpak run", res_text)
                    self.assertIn("fell back to forced close", res_text)
                    self.assertEqual(len(ctrl_q_cmds), 1)
                    self.assertEqual(len(windowclose_cmds), 1)
                    self.assertEqual(stopped, [(1, "vn.risotech.yard")])
                    self.assertTrue((results / "flatpak-portals/file-assoc-lifecycle.jsonl").is_file())
                else:
                    self.assertTrue(res_text.startswith("FAIL\n"), res_text)
                    self.assertIn("OpenURI Flatpak run", res_text)
                    self.assertIn("fell back to forced close", res_text)
                    self.assertEqual(len(ctrl_q_cmds), 2)
                    self.assertEqual(len(windowclose_cmds), 1)
                    self.assertEqual(stopped, [(2, "vn.risotech.yard")])
                    self.assertTrue((results / "flatpak-portals/open-uri-lifecycle.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()
