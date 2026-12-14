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
EXPECTED_COMMIT = "ced86ac9fda192ffb1b8e6ceae468c3e93e9ef11"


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
        r["stderr"] += "Planted refused audio comment 5101\n"
        with self.assertRaisesRegex(AssertionError, "leaked"):
            checks.verify_refusal(
                r, config=cfg, out_dir=out_missing, expected_field="release.linux.categories",
                expect_config_refusal=True, allowed_config_paths=(str(cfg),),
                disallowed_markers=(), planted_content_markers=("Planted refused audio comment 5101",),
            )

    def make_flatpak_manifest_dict(
        self,
        *,
        source,
        commit=EXPECTED_COMMIT,
        config,
        icon_path,
        metainfo_path=None,
        expect_network=False,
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
        if expect_network:
            inline_lines.append("network = true")
        sources = [
            {"type": "git", "url": f"file://{source}", "commit": commit},
            {"type": "dir", "path": "share", "dest": "share"},
            "cargo-sources.json",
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
        cargo_sources=None,
        icon_width=1024,
        with_metainfo=True,
    ):
        out_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = out_dir / "vn.risotech.yard.json"
        manifest_path.write_text(json.dumps(manifest_dict, indent=2) + "\n", encoding="utf-8")
        if not manifest_only:
            sources_data = (
                [{"type": "inline", "dest": "cargo", "dest-filename": "config", "contents": ""}]
                if cargo_sources is None
                else cargo_sources
            )
            (out_dir / "cargo-sources.json").write_text(json.dumps(sources_data), encoding="utf-8")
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
            "icons/hicolor/512x512/apps/vn.risotech.yard.png": make_png(512),
        }
        if icon_width >= 1024:
            files["icons/hicolor/1024x1024/apps/vn.risotech.yard.png"] = make_png(1024)
        if with_metainfo:
            files["metainfo/vn.risotech.yard.metainfo.xml"] = rendered_metainfo().encode("utf-8")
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
                 "message": "source generator finished",
                 "fields": {"tool": "flatpak-cargo-generator", "status": 0}}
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

        # Reject wrong runtime, missing PRODUCT_CONFIG, build network, git branch, missing file source.
        mutations = [
            ("wrong-runtime-version", lambda d: d.__setitem__("runtime-version", "25.08")),
            ("wrong-sdk-ext", lambda d: d.__setitem__("sdk-extensions", [])),
            ("missing-product-config", lambda d: d["build-options"]["env"].pop("PRODUCT_CONFIG")),
            ("build-network", lambda d: d["build-options"].__setitem__("build-args", ["--share=network"])),
            ("git-branch", lambda d: d["modules"][0]["sources"][0].__setitem__("branch", "main")),
            ("missing-cargo-sources", lambda d: d["modules"][0]["sources"].remove("cargo-sources.json")),
            ("missing-icon-file-source", lambda d: d["modules"][0]["sources"].pop(5)),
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
                    )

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
            source=source, config=cfg, icon_path=icon, metainfo_path=meta,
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
        self.assertTrue(any("cargo_sources=1" in line for line in evidence))

        # Empty cargo-sources.json must fail.
        (out_dir / "cargo-sources.json").write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "non-empty JSON array"):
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
            source=source, config=cfg, icon_path=icon, metainfo_path=meta, expect_network=True,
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

        valid_net = "[Context]\nshared=ipc;network;\nsockets=wayland;fallback-x11;\ndevices=dri;\n"
        checks.verify_flatpak_permissions(valid_net, expect_network=True)
        with self.assertRaisesRegex(AssertionError, "shared mismatch"):
            checks.verify_flatpak_permissions(valid_net, expect_network=False)

        bad_cases = [
            ("missing-context", "[Environment]\nFOO=1\n"),
            ("filesystem-home", valid_no_net + "filesystems=home;\n"),
            ("filesystem-host", valid_no_net + "filesystems=host;\n"),
            ("socket-x11", "[Context]\nshared=ipc;\nsockets=wayland;x11;\ndevices=dri;\n"),
            ("session-bus-socket", "[Context]\nshared=ipc;\nsockets=wayland;fallback-x11;session-bus;\ndevices=dri;\n"),
            ("devices-all", "[Context]\nshared=ipc;\nsockets=wayland;fallback-x11;\ndevices=all;\n"),
            ("session-bus-policy", valid_no_net + "\n[Session Bus Policy]\norg.freedesktop.Notifications=talk\n"),
            ("system-bus-policy", valid_no_net + "\n[System Bus Policy]\norg.freedesktop.NetworkManager=talk\n"),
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
             "target": "gpui_linux::linux::x11::client",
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
            "2026-12-14T16:00:01Z ERROR [gpui_linux::linux::x11::client] Found no xinput mouse pointers.\n"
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

    def test_non_linux_host_skips_cleanly(self):
        out = self.root / "results-win"
        with patch.object(checks, "is_linux_host", return_value=False):
            checks.main(self.root / "yard", out)
        self.assertFalse(out.exists())

    def test_report_rows_linux_and_empty_windows(self):
        feature = json.loads((FEATURE_DIR / "feature.json").read_text(encoding="utf-8"))
        statuses = {
            "linux-metadata-bundle": ("PASS", "ok"),
            "linux-metadata-refused": ("FAIL", "Original failure detail"),
            "linux-metadata-absent": ("PASS", "ok"),
            "flatpak-manifest": ("PASS", "ok"),
            "flatpak-build-run": ("PASS", "ok"),
        }
        report = SimpleNamespace(
            read_case=lambda name, os_name: {
                "case": name,
                "status": statuses[name][0],
                "detail": statuses[name][1],
                "evidence": [],
            }
        )
        linux_rows = report_mod.rows(report, feature, "linux")
        self.assertEqual([r["case"] for r in linux_rows], list(checks.LINUX_CASES))
        self.assertIn("desktop-file-validate", linux_rows[0]["detail"])
        self.assertIn("appstreamcli validate --no-net", linux_rows[0]["detail"])
        self.assertEqual(linux_rows[1]["detail"], "Original failure detail")
        self.assertIn("StartupWMClass", linux_rows[2]["detail"])
        self.assertIn("flatpak-builder-lint manifest", linux_rows[3]["detail"])
        self.assertIn("flatpak info --show-permissions", linux_rows[4]["detail"])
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
        self.assertIn("desktop-file-utils appstream flatpak flatpak-builder", workflow)
        self.assertIn("flatpak-cargo-generator", workflow)
        self.assertIn("org.freedesktop.Platform//26.08", workflow)
        self.assertIn("org.freedesktop.Sdk//26.08", workflow)
        self.assertIn("org.freedesktop.Sdk.Extension.rust-stable//26.08", workflow)
        self.assertIn("org.flatpak.Builder", workflow)
        self.assertIn("~/.local/share/flatpak", workflow)
        self.assertIn("~/.cache/yard-flatpak-builder-state", workflow)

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


if __name__ == "__main__":
    unittest.main()
