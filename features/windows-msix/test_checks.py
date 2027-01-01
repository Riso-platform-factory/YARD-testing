"""Unit tests for features/windows-msix/checks.py and report.py."""

import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile
import zlib

FEATURE_DIR = Path(__file__).resolve().parent
REPO = FEATURE_DIR.parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checks = load_module("windows_msix_checks", FEATURE_DIR / "checks.py")
report_mod = load_module("windows_msix_report", FEATURE_DIR / "report.py")
features_mod = load_module("yard_features", REPO / "scripts/features.py")


def png_chunk(kind, payload):
    crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)


def make_valid_png(width, height=None, *, color_type=6, bit_depth=8):
    height = width if height is None else height
    channels = checks.PNG_COLOR_TYPES[color_type][0]
    row_bytes = (width * channels * bit_depth + 7) // 8
    raw = b"".join(b"\x00" + (b"\x7f" * row_bytes) for _ in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"IDAT", zlib.compress(raw))
        + png_chunk(b"IEND", b"")
    )


def jsonl(records):
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records)


def make_manifest_xml(
    *,
    identity=checks.TEST_IDENTITY,
    publisher=checks.TEST_PUBLISHER,
    publisher_display=checks.TEST_PUBLISHER_DISPLAY,
    version=checks.TEST_VERSION,
    arch="x64",
    min_version="10.0.19041.0",
    max_tested="10.0.19041.0",
    device_family="Windows.Desktop",
    runtime_behavior="packagedClassicApp",
    trust_level="mediumIL",
    entry_point="Windows.FullTrustApplication",
    executable="yard.exe",
    scheme="yard",
    proto_params="&quot;%1&quot;",
    fta_name="file0",
    fta_display=checks.TEST_FILE_TYPE_NAME,
    fta_exts=(".yardnote", ".ynote"),
    fta_params="&quot;%1&quot;",
    capability="runFullTrust",
    logo_50=r"Assets\icon-50.png",
    logo_150=r"Assets\icon-150.png",
    logo_44=r"Assets\icon-44.png",
):
    file_type_lines = "\n".join(
        f"          <uap:FileType>{ext}</uap:FileType>" for ext in fta_exts
    )
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"\n'
        ' xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"\n'
        ' xmlns:uap3="http://schemas.microsoft.com/appx/manifest/uap/windows10/3"\n'
        ' xmlns:uap10="http://schemas.microsoft.com/appx/manifest/uap/windows10/10"\n'
        ' xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"\n'
        ' IgnorableNamespaces="uap uap3 uap10 rescap">\n'
        f'  <Identity Name="{identity}" Publisher="{publisher}" Version="{version}" ProcessorArchitecture="{arch}"/>\n'
        "  <Properties>\n"
        "    <DisplayName>yard</DisplayName>\n"
        f"    <PublisherDisplayName>{publisher_display}</PublisherDisplayName>\n"
        f"    <Logo>{logo_50}</Logo>\n"
        "  </Properties>\n"
        '  <Resources><Resource Language="en-us"/></Resources>\n'
        f'  <Dependencies><TargetDeviceFamily Name="{device_family}" MinVersion="{min_version}" MaxVersionTested="{max_tested}"/></Dependencies>\n'
        "  <Applications>\n"
        f'    <Application Id="App" Executable="{executable}" EntryPoint="{entry_point}" '
        f'uap10:RuntimeBehavior="{runtime_behavior}" uap10:TrustLevel="{trust_level}">\n'
        f'      <uap:VisualElements DisplayName="yard" Description="yard" BackgroundColor="transparent" '
        f'Square150x150Logo="{logo_150}" Square44x44Logo="{logo_44}"/>\n'
        "      <Extensions>\n"
        f'        <uap:Extension Category="windows.protocol"><uap3:Protocol Name="{scheme}" Parameters="{proto_params}"/></uap:Extension>\n'
        f'        <uap:Extension Category="windows.fileTypeAssociation"><uap3:FileTypeAssociation Name="{fta_name}" Parameters="{fta_params}">'
        f"<uap:DisplayName>{fta_display}</uap:DisplayName><uap:SupportedFileTypes>\n"
        f"{file_type_lines}\n"
        "        </uap:SupportedFileTypes></uap3:FileTypeAssociation></uap:Extension>\n"
        "      </Extensions>\n"
        "    </Application>\n"
        "  </Applications>\n"
        f'  <Capabilities><rescap:Capability Name="{capability}"/></Capabilities>\n'
        "</Package>\n"
    )


class WindowsMsixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def make_fake_source(self, icon_rel="icon.png"):
        source = self.root / "yard"
        yard_dir = source / "app/yard"
        yard_dir.mkdir(parents=True, exist_ok=True)
        icon_file = yard_dir / icon_rel
        icon_file.parent.mkdir(parents=True, exist_ok=True)
        icon_file.write_bytes(make_valid_png(512))
        (yard_dir / "product.toml").write_text(
            'name = "yard"\n'
            'version = "0.1.0"\n'
            'identifier = "vn.risotech.yard"\n'
            'url_scheme = "yard"\n'
            f'icon = "{icon_rel}"\n',
            encoding="utf-8",
        )
        return source

    def make_preview_output(self, out_dir, *, xml_text=None, sizes=(50, 150, 44)):
        out_dir = Path(out_dir)
        assets = out_dir / "Assets"
        assets.mkdir(parents=True, exist_ok=True)
        manifest = out_dir / "AppxManifest.xml"
        manifest.write_text(
            make_manifest_xml() if xml_text is None else xml_text,
            encoding="utf-8",
        )
        for name, px in zip(("icon-50.png", "icon-150.png", "icon-44.png"), sizes):
            (assets / name).write_bytes(make_valid_png(px))
        return manifest, assets

    def preview_lifecycle(self, config, *, steps=checks.PREVIEW_STEPS, fmt="msix", extra_records=()):
        records = [
            {"kind": "run-start", "t": 1, "name": "xtask", "version": "0.1.0", "os": "linux"},
            {
                "kind": "group-start",
                "t": 2,
                "id": 1,
                "parent": None,
                "name": "bundle-windows",
                "fields": {"config": str(config), "dev": False, "format": fmt},
            },
            {
                "kind": "line",
                "t": 3,
                "group": 1,
                "level": "DEBUG",
                "target": "xtask::dev::bundle::windows::msix",
                "message": "arguments",
                "fields": {},
            },
            {
                "kind": "group-start",
                "t": 4,
                "id": 2,
                "parent": 1,
                "name": "build-config-read",
                "fields": {"file": str(config)},
            },
            {
                "kind": "line",
                "t": 5,
                "group": 2,
                "level": "DEBUG",
                "target": "yard_build_config::config",
                "message": "release",
                "fields": {"dmg": False, "macos_signed": False, "windows_signed": False, "windows_msix": True},
            },
            {"kind": "group-end", "t": 6, "id": 2, "outcome": "success"},
            *[
                {
                    "kind": "line",
                    "t": 10 + i,
                    "group": 1,
                    "level": "DEBUG",
                    "target": "xtask::dev::bundle",
                    "message": step,
                    "fields": {},
                }
                for i, step in enumerate(steps)
            ],
            *extra_records,
            {"kind": "group-end", "t": 20, "id": 1, "outcome": "success"},
            {"kind": "run-end", "t": 21},
        ]
        return jsonl(records)

    def refusal_result(self, config, case, *, stderr=None, extra_records=(), xtask_log=None):
        if stderr is None:
            stderr = (
                "    Finished `dev` profile [unoptimized] target(s) in 0.05s\n"
                "     Running `target/debug/xtask bundle windows ...`\n"
                f"{case.expected_step}: refused\n"
            )
        if xtask_log is None:
            xtask_log = "2026-12-14T00:00:00Z INFO  [yard_log::diagnostic_log] xtask 0.1.0 (dev.yard.xtask) starting\n"
        records = [
            {"kind": "run-start", "t": 1, "name": "xtask", "version": "0.1.0", "os": "linux"},
            {
                "kind": "group-start",
                "t": 2,
                "id": 1,
                "parent": None,
                "name": "bundle-windows",
                "fields": {
                    "config": str(config),
                    "dev": "--dev" in case.args,
                    "format": case.expected_format,
                },
            },
            {
                "kind": "line",
                "t": 3,
                "group": 1,
                "level": "INFO",
                "target": "xtask::dev::bundle::windows",
                "message": "refused: invalid MSIX request; manifest-only output uses preview_msix",
                "fields": {"step": case.expected_step},
            },
            *extra_records,
            {"kind": "group-end", "t": 4, "id": 1, "outcome": "success"},
            {"kind": "run-end", "t": 5},
        ]
        return {
            "returncode": 1,
            "stdout": "",
            "stderr": stderr,
            "lifecycle": jsonl(records),
            "xtask_log": xtask_log,
        }

    def test_prepare_config_copies_icon_and_rewrites_path(self):
        for icon_rel in ("icon.png", "assets/app-icon.png"):
            with self.subTest(icon_rel=icon_rel):
                source = self.make_fake_source(icon_rel=icon_rel)
                cfg_dir = self.root / f"cfg-{icon_rel.replace('/', '-')}"
                config, text, icon_copy = checks.prepare_config(
                    source, cfg_dir, checks.PREVIEW_EXTRA_TOML
                )
                self.assertEqual(config, cfg_dir / "product.toml")
                self.assertEqual(icon_copy, cfg_dir / checks.PLANTED_ICON_NAME)
                self.assertEqual(checks.decode_png_dimensions(icon_copy), (512, 512))
                self.assertIn(f'icon = "{checks.PLANTED_ICON_NAME}"', text)
                self.assertIn("[release.windows.msix]", text)
                self.assertIn("[[file_types]]", text)

        source = self.make_fake_source()
        plain_cfg, plain_text, _ = checks.prepare_config(source, self.root / "cfg-plain", "")
        self.assertTrue(plain_cfg.is_file())
        self.assertNotIn("[release.windows.msix]", plain_text)

    def test_decode_png_dimensions_validates_real_pngs_and_rejects_corrupt_ones(self):
        for size in (50, 150, 44):
            for color_type in (2, 6):
                p = self.root / f"ok-{size}-{color_type}.png"
                p.write_bytes(make_valid_png(size, color_type=color_type))
                self.assertEqual(checks.decode_png_dimensions(p), (size, size))

        # Corrupt IDAT zlib payload with valid chunk CRCs (must still fail).
        ihdr = struct.pack(">IIBBBBB", 50, 50, 8, 6, 0, 0, 0)
        bad_idat = (
            b"\x89PNG\r\n\x1a\n"
            + png_chunk(b"IHDR", ihdr)
            + png_chunk(b"IDAT", b"\xff\xff\xff\xff")
            + png_chunk(b"IEND", b"")
        )
        p_bad = self.root / "bad-idat.png"
        p_bad.write_bytes(bad_idat)
        with self.assertRaises(ValueError):
            checks.decode_png_dimensions(p_bad)

        # Bad CRC.
        good = bytearray(make_valid_png(44))
        good[-1] ^= 0xFF
        p_crc = self.root / "bad-crc.png"
        p_crc.write_bytes(bytes(good))
        with self.assertRaises(ValueError):
            checks.decode_png_dimensions(p_crc)

        # Truncated scanline payload.
        p_short = self.root / "short-raw.png"
        p_short.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + png_chunk(b"IHDR", ihdr)
            + png_chunk(b"IDAT", zlib.compress(b"\x00" * 10))
            + png_chunk(b"IEND", b"")
        )
        with self.assertRaises(ValueError):
            checks.decode_png_dimensions(p_short)

    def test_verify_manifest_checks_all_required_fields_and_logos(self):
        out = self.root / "manifest-ok"
        manifest, _ = self.make_preview_output(out)
        checks.verify_manifest(manifest, out)

        mutations = {
            "bad-xml": "<Package>",
            "wrong-identity": make_manifest_xml(identity="Other.App"),
            "wrong-publisher": make_manifest_xml(publisher="CN=Other"),
            "wrong-version": make_manifest_xml(version="0.1.0.0"),
            "wrong-arch": make_manifest_xml(arch="arm64"),
            "wrong-min-version": make_manifest_xml(min_version="10.0.17763.0"),
            "wrong-max-tested": make_manifest_xml(max_tested="10.0.17763.0"),
            "wrong-device-family": make_manifest_xml(device_family="Windows.Universal"),
            "wrong-runtime-behavior": make_manifest_xml(runtime_behavior="win32"),
            "wrong-trust-level": make_manifest_xml(trust_level="appContainer"),
            "wrong-capability": make_manifest_xml(capability="broadFileSystemAccess"),
            "wrong-scheme": make_manifest_xml(scheme="other"),
            "wrong-proto-params": make_manifest_xml(proto_params="%1"),
            "wrong-fta-params": make_manifest_xml(fta_params="%1"),
            "wrong-fta-exts": make_manifest_xml(fta_exts=(".ynote", ".yardnote")),
            "duplicate-logos": make_manifest_xml(logo_44=r"Assets\icon-50.png"),
            "traversal-logo": make_manifest_xml(logo_50=r"..\icon-50.png"),
        }
        for name, bad_xml in mutations.items():
            with self.subTest(mutation=name):
                case_out = self.root / f"manifest-{name}"
                bad_manifest, _ = self.make_preview_output(case_out, xml_text=bad_xml)
                with self.assertRaises(AssertionError):
                    checks.verify_manifest(bad_manifest, case_out)

        # Wrong logo dimensions fail.
        wrong_px_out = self.root / "manifest-wrong-px"
        wrong_manifest, _ = self.make_preview_output(wrong_px_out, sizes=(50, 150, 48))
        with self.assertRaises(AssertionError):
            checks.verify_manifest(wrong_manifest, wrong_px_out)

    def test_verify_preview_passes_and_rejects_regressions(self):
        source = self.make_fake_source()
        temp_root = self.root / "preview-root"
        config, _, icon = checks.prepare_config(source, temp_root / "cfg", checks.PREVIEW_EXTRA_TOML)
        out_dir = temp_root / "out-store"
        manifest, assets = self.make_preview_output(out_dir)

        base_run = {
            "returncode": 0,
            "stdout": "\n".join([*checks.PREVIEW_STEPS, str(manifest), str(assets)]) + "\n",
            "stderr": (
                "    Finished `dev` profile [unoptimized] target(s) in 0.04s\n"
                f"     Running `target/debug/xtask bundle windows --format msix --config {config} --out {out_dir}`\n"
            ),
            "lifecycle": self.preview_lifecycle(
                config,
                extra_records=[
                    {"kind": "group-start", "t": 1, "id": 99, "parent": None, "name": "log-open", "fields": {}},
                    {"kind": "line", "t": 1, "group": 99, "level": "DEBUG", "target": "yard_log",
                     "message": "opened", "fields": {"diagnostic": "/var/target/xtask.log"}},
                    {"kind": "group-end", "t": 1, "id": 99, "outcome": "success"},
                ],
            ),
            "xtask_log": "2026-12-14T00:00:00Z INFO  [yard_log::diagnostic_log] xtask 0.1.0 (dev.yard.xtask) starting\n",
        }
        xml_text, summary = checks.verify_preview(
            base_run,
            profile="store",
            config=config,
            icon_path=icon,
            out_dir=out_dir,
            temp_root=temp_root,
        )
        self.assertIn("<Package", xml_text)
        self.assertIn("exit=0", summary)

        scenarios = (
            "nonzero-exit",
            "compiling-line",
            "wrong-format",
            "missing-step",
            "reordered-steps",
            "trace-warn",
            "log-error",
            "leaked-publisher-stderr",
            "leaked-publisher-lifecycle",
            "leaked-publisher-xtask-log",
            "leaked-out-path-lifecycle",
            "leaked-icon-name-lifecycle",
            "leaked-manifest-path-xtask-log",
            "leftover-staging",
        )
        for scenario in scenarios:
            with self.subTest(scenario=scenario):
                case_out = self.root / f"preview-neg-{scenario}"
                c_manifest, c_assets = self.make_preview_output(case_out)
                run = {
                    **base_run,
                    "stdout": "\n".join([*checks.PREVIEW_STEPS, str(c_manifest), str(c_assets)]) + "\n",
                }
                if scenario == "nonzero-exit":
                    run["returncode"] = 1
                elif scenario == "compiling-line":
                    run["stderr"] = "   Compiling yard v0.1.0\n" + run["stderr"]
                elif scenario == "wrong-format":
                    run["lifecycle"] = self.preview_lifecycle(config, fmt="inno")
                elif scenario == "missing-step":
                    run["lifecycle"] = self.preview_lifecycle(config, steps=("manifest", "assets"))
                elif scenario == "reordered-steps":
                    run["lifecycle"] = self.preview_lifecycle(
                        config, steps=("assets", "manifest", "publish")
                    )
                elif scenario == "trace-warn":
                    run["lifecycle"] = self.preview_lifecycle(
                        config,
                        extra_records=[{
                            "kind": "line", "t": 15, "group": 1, "level": "WARN",
                            "target": "xtask", "message": "warning", "fields": {},
                        }],
                    )
                elif scenario == "log-error":
                    run["xtask_log"] += "2026-12-14T00:00:01Z ERROR [xtask] boom\n"
                elif scenario == "leaked-publisher-stderr":
                    run["stderr"] += checks.PLANTED_PUB_TOKEN + "\n"
                elif scenario == "leaked-publisher-lifecycle":
                    run["lifecycle"] = self.preview_lifecycle(
                        config,
                        extra_records=[{
                            "kind": "line", "t": 15, "group": 1, "level": "DEBUG",
                            "target": "xtask", "message": checks.TEST_PUBLISHER, "fields": {},
                        }],
                    )
                elif scenario == "leaked-publisher-xtask-log":
                    run["xtask_log"] += f"2026-12-14T00:00:01Z INFO [xtask] {checks.PLANTED_ORG_TOKEN}\n"
                elif scenario == "leaked-out-path-lifecycle":
                    run["lifecycle"] = self.preview_lifecycle(
                        config,
                        extra_records=[{
                            "kind": "line", "t": 15, "group": 1, "level": "DEBUG",
                            "target": "xtask", "message": "wrote", "fields": {"out": str(case_out)},
                        }],
                    )
                elif scenario == "leaked-icon-name-lifecycle":
                    run["lifecycle"] = self.preview_lifecycle(
                        config,
                        extra_records=[{
                            "kind": "line", "t": 15, "group": 1, "level": "DEBUG",
                            "target": "xtask", "message": checks.PLANTED_ICON_NAME, "fields": {},
                        }],
                    )
                elif scenario == "leaked-manifest-path-xtask-log":
                    run["xtask_log"] += f"2026-12-14T00:00:01Z INFO [xtask] wrote {c_manifest}\n"
                elif scenario == "leftover-staging":
                    (case_out / ".bundle-msix-123").mkdir()

                with self.assertRaises(AssertionError):
                    checks.verify_preview(
                        run,
                        profile="store",
                        config=config,
                        icon_path=icon,
                        out_dir=case_out,
                        temp_root=temp_root,
                    )

    def test_verify_refusal_covers_all_six_cases_and_rejects_regressions(self):
        source = self.make_fake_source()
        self.assertEqual(len(checks.REFUSAL_CASES), 6)
        for case in checks.REFUSAL_CASES:
            with self.subTest(case=case.label):
                temp_root = self.root / f"refuse-{case.label}"
                config, _, icon = checks.prepare_config(source, temp_root / "cfg", case.extra_toml)
                out_dir = temp_root / f"out-{case.label}"
                run = self.refusal_result(config, case)
                summary = checks.verify_refusal(
                    run,
                    label=case.label,
                    expected_format=case.expected_format,
                    expected_step=case.expected_step,
                    config=config,
                    icon_path=icon,
                    out_dir=out_dir,
                    temp_root=temp_root,
                )
                self.assertIn("INFO", summary)

        case = checks.REFUSAL_CASES[4]  # store-zero-major
        temp_root = self.root / "refuse-neg"
        config, _, icon = checks.prepare_config(source, temp_root / "cfg", case.extra_toml)
        out_dir = temp_root / "out-neg"

        for scenario in (
            "zero-exit",
            "compiling",
            "printed-step",
            "created-out",
            "trace-error",
            "log-error",
            "missing-info-refusal",
            "wrong-format",
            "leaked-publisher",
            "leaked-out-path",
        ):
            with self.subTest(scenario=scenario):
                run = self.refusal_result(config, case)
                case_out = out_dir
                if scenario == "zero-exit":
                    run["returncode"] = 0
                elif scenario == "compiling":
                    run["stderr"] = "   Compiling yard v0.1.0\n" + run["stderr"]
                elif scenario == "printed-step":
                    run["stdout"] = "manifest\n"
                elif scenario == "created-out":
                    case_out = self.root / "created-out"
                    case_out.mkdir(exist_ok=True)
                elif scenario == "trace-error":
                    run = self.refusal_result(
                        config,
                        case,
                        extra_records=[{
                            "kind": "line", "t": 4, "group": 1, "level": "ERROR",
                            "target": "xtask", "message": "failed", "fields": {},
                        }],
                    )
                elif scenario == "log-error":
                    run["xtask_log"] += "2026-12-14T00:00:01Z ERROR [xtask] failed\n"
                elif scenario == "missing-info-refusal":
                    run["lifecycle"] = run["lifecycle"].replace("refused: ", "rejected: ")
                elif scenario == "wrong-format":
                    run["lifecycle"] = run["lifecycle"].replace('"format": "msix"', '"format": "inno"')
                elif scenario == "leaked-publisher":
                    run["stderr"] += checks.TEST_PUBLISHER + "\n"
                elif scenario == "leaked-out-path":
                    run = self.refusal_result(
                        config,
                        case,
                        extra_records=[{
                            "kind": "line", "t": 4, "group": 1, "level": "DEBUG",
                            "target": "xtask", "message": str(out_dir), "fields": {},
                        }],
                    )
                with self.assertRaises(AssertionError):
                    checks.verify_refusal(
                        run,
                        label=case.label,
                        expected_format=case.expected_format,
                        expected_step=case.expected_step,
                        config=config,
                        icon_path=icon,
                        out_dir=case_out,
                        temp_root=temp_root,
                    )

    def test_find_makeappx_picks_highest_sdk_version_and_validates_without_nv(self):
        pf86 = self.root / "pf86"
        for ver in ("10.0.19041.0", "10.0.26100.0", "10.0.22621.0"):
            tool = pf86 / "Windows Kits" / "10" / "bin" / ver / "x64" / "MakeAppx.exe"
            tool.parent.mkdir(parents=True, exist_ok=True)
            tool.write_bytes(b"")
        found = checks.find_makeappx({"PATH": "", "ProgramFiles(x86)": str(pf86)})
        self.assertEqual(found, pf86 / "Windows Kits/10/bin/10.0.26100.0/x64/MakeAppx.exe")

        preview_dir = self.root / "preview-for-makeappx"
        self.make_preview_output(preview_dir)
        pe_source = self.root / "xtask.exe"
        pe_source.write_bytes(b"MZ\x90\x00fake-pe")

        seen_cmd = []

        def fake_run(cmd, **kwargs):
            seen_cmd.extend(cmd)
            stage_dir = Path(cmd[cmd.index("/d") + 1])
            msix_path = Path(cmd[cmd.index("/p") + 1])
            self.assertTrue((stage_dir / "AppxManifest.xml").is_file())
            self.assertTrue((stage_dir / "Assets" / "icon-50.png").is_file())
            self.assertTrue((stage_dir / "yard.exe").is_file())
            msix_path.write_bytes(b"PK\x03\x04msix")
            return SimpleNamespace(returncode=0, stdout="Package creation succeeded.")

        with patch.object(checks.subprocess, "run", side_effect=fake_run):
            note = checks.validate_with_makeappx(found, preview_dir, pe_source)
        self.assertNotIn("/nv", seen_cmd)
        self.assertIn("pack", seen_cmd)
        self.assertIn("10.0.26100.0", note)

        with patch.object(
            checks.subprocess,
            "run",
            return_value=SimpleNamespace(returncode=1, stdout="MakeAppx : error : schema violation"),
        ):
            with self.assertRaises(AssertionError):
                checks.validate_with_makeappx(found, preview_dir, pe_source)

    def test_report_summarizes_pass_and_preserves_failures(self):
        feature = json.loads((FEATURE_DIR / "feature.json").read_text(encoding="utf-8"))
        for os_name, expected_count in (("linux", 2), ("windows", 8)):
            fake = SimpleNamespace(
                read_case=lambda name, os_n: {
                    "case": name,
                    "status": "FAIL" if name == "msix-refused" else "PASS",
                    "detail": "Original failure detail",
                    "evidence": [],
                }
            )
            rows = report_mod.rows(fake, feature, os_name)
            self.assertEqual(len(rows), expected_count)
            self.assertIn("AppxManifest.xml", rows[0]["detail"])
            self.assertEqual("MakeAppx.exe" in rows[0]["detail"], os_name == "windows")
            self.assertEqual(rows[1]["detail"], "Original failure detail")
            if os_name == "windows":
                self.assertIn("Get-AuthenticodeSignature", rows[2]["detail"])
                self.assertIn("NotSigned", rows[3]["detail"])
                self.assertIn("signtool verify /pa", rows[4]["detail"])
                self.assertIn("Add-AppxPackage", rows[5]["detail"])
                self.assertIn("instance-request", rows[6]["detail"])
                self.assertIn("Remove-AppxPackage", rows[7]["detail"])

    def test_feature_registration_and_no_issues(self):
        plan = features_mod.selected_features("windows-msix")
        self.assertEqual(len(plan), 1)
        feature = plan[0]
        self.assertEqual(feature["commit"], "cf309f9e0f31ef50d4a066c15ce996ab6684a878")
        self.assertIsNone(feature["tour"])
        self.assertEqual(feature["cases"]["linux"], list(checks.LINUX_CASES))
        self.assertEqual(feature["cases"]["windows"], list(checks.WINDOWS_CASES))
        self.assertEqual(feature["no_app_cases"], list(checks.WINDOWS_CASES))
        self.assertEqual(features_mod.issue_matrix(plan), [])
        listed = (REPO / "features.txt").read_text(encoding="utf-8").strip().split(",")
        self.assertIn("windows-msix", listed)
        workflow = (REPO / ".github/workflows/runner-tests.yml").read_text(encoding="utf-8")
        self.assertIn(",windows-msix", workflow)

    def make_pe_bytes(self, *, machine=0x8664, opt_magic=0x020B, pe_offset=0x80):
        buf = bytearray(pe_offset + 64)
        buf[0:2] = b"MZ"
        struct.pack_into("<I", buf, 0x3C, pe_offset)
        buf[pe_offset : pe_offset + 4] = b"PE\x00\x00"
        struct.pack_into("<H", buf, pe_offset + 4, machine)
        struct.pack_into("<H", buf, pe_offset + 24, opt_magic)
        return bytes(buf)

    def make_msix_zip(
        self,
        msix_path,
        *,
        xml_text=None,
        exe_name="yard.exe",
        exe_bytes=None,
        include_signature=True,
        sizes=(50, 150, 44),
        include_manifest=True,
    ):
        msix_path = Path(msix_path)
        msix_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(msix_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            if include_manifest:
                zf.writestr(
                    "AppxManifest.xml",
                    make_manifest_xml() if xml_text is None else xml_text,
                )
            for name, px in zip(("Assets/icon-50.png", "Assets/icon-150.png", "Assets/icon-44.png"), sizes):
                zf.writestr(name, make_valid_png(px))
            if exe_name is not None:
                zf.writestr(exe_name, self.make_pe_bytes() if exe_bytes is None else exe_bytes)
            if include_signature:
                zf.writestr("AppxSignature.p7x", b"PKCX-fake-signature")
        return msix_path

    def pack_lifecycle(
        self,
        config,
        *,
        profile="sideload",
        steps=None,
        fmt="msix",
        extra_records=(),
        nested_build=True,
    ):
        if steps is None:
            steps = checks.PACK_SIDELOAD_STEPS if profile == "sideload" else checks.PACK_STORE_STEPS
        records = [
            {"kind": "run-start", "t": 1, "name": "xtask", "version": "0.1.0", "os": "windows"},
            {
                "kind": "group-start",
                "t": 2,
                "id": 1,
                "parent": None,
                "name": "bundle-windows",
                "fields": {"config": str(config), "dev": False, "format": fmt},
            },
            {
                "kind": "group-start",
                "t": 3,
                "id": 2,
                "parent": 1,
                "name": "build-config-read",
                "fields": {"file": str(config)},
            },
            {
                "kind": "line",
                "t": 4,
                "group": 2,
                "level": "DEBUG",
                "target": "yard_build_config::config",
                "message": "release",
                "fields": {"windows_msix": True},
            },
            {"kind": "group-end", "t": 5, "id": 2, "outcome": "success"},
            {
                "kind": "line",
                "t": 6,
                "group": 1,
                "level": "DEBUG",
                "target": "xtask::dev::bundle",
                "message": "stages",
                "fields": {},
            },
        ]
        t = 10
        for step in steps:
            if step == "build" and nested_build:
                records.append({
                    "kind": "group-start",
                    "t": t,
                    "id": 3,
                    "parent": 1,
                    "name": "build",
                    "fields": {"target": "x86_64-pc-windows-msvc"},
                })
                records.append({
                    "kind": "line",
                    "t": t + 1,
                    "group": 3,
                    "level": "DEBUG",
                    "target": "xtask::dev::bundle",
                    "message": "build",
                    "fields": {},
                })
                records.append({"kind": "group-end", "t": t + 2, "id": 3, "outcome": "success"})
                t += 3
            else:
                records.append({
                    "kind": "line",
                    "t": t,
                    "group": 1,
                    "level": "DEBUG",
                    "target": "xtask::dev::bundle",
                    "message": step,
                    "fields": {},
                })
                t += 1
        records.extend(extra_records)
        records.append({"kind": "group-end", "t": t + 5, "id": 1, "outcome": "success"})
        records.append({"kind": "run-end", "t": t + 6})
        return jsonl(records)

    def test_refusal_cases_for_linux_and_windows(self):
        linux_labels = [c.label for c in checks.refusal_cases_for("linux")]
        win_labels = [c.label for c in checks.refusal_cases_for("windows")]
        self.assertEqual(len(linux_labels), 6)
        self.assertEqual(len(win_labels), 6)
        self.assertIn("full-msix-without-manifest-only", linux_labels)
        self.assertNotIn("full-msix-without-manifest-only", win_labels)
        self.assertIn("sideload-missing-secrets", win_labels)
        self.assertNotIn("sideload-missing-secrets", linux_labels)

    def test_verify_x64_pe_accepts_x64_and_rejects_others(self):
        checks.verify_x64_pe(self.make_pe_bytes(), "yard.exe")
        for label, bad in (
            ("empty", b""),
            ("not-mz", b"ELF" + b"\x00" * 128),
            ("bad-offset", b"MZ" + b"\x00" * 0x3A + struct.pack("<I", 0xFFFF)),
            ("bad-pe-sig", b"MZ" + b"\x00" * 0x3A + struct.pack("<I", 0x40) + b"NOPE" + b"\x00" * 40),
            ("x86-machine", self.make_pe_bytes(machine=0x014C)),
            ("arm64-machine", self.make_pe_bytes(machine=0xAA64)),
            ("pe32-magic", self.make_pe_bytes(opt_magic=0x010B)),
        ):
            with self.subTest(label=label):
                with self.assertRaises(AssertionError):
                    checks.verify_x64_pe(bad, label)

    def test_verify_msix_archive_checks_manifest_pe_and_signature(self):
        signed_zip = self.make_msix_zip(self.root / "signed.msix", include_signature=True)
        xml_text, exe = checks.verify_msix_archive(signed_zip, expect_signed=True)
        self.assertIn("<Package", xml_text)
        self.assertEqual(exe, "yard.exe")

        unsigned_zip = self.make_msix_zip(self.root / "store.msix", include_signature=False)
        checks.verify_msix_archive(unsigned_zip, expect_signed=False)

        with self.assertRaises(AssertionError):
            checks.verify_msix_archive(unsigned_zip, expect_signed=True)
        with self.assertRaises(AssertionError):
            checks.verify_msix_archive(signed_zip, expect_signed=False)

        for label, kwargs in (
            ("missing-manifest", {"include_manifest": False}),
            ("missing-exe", {"exe_name": None}),
            ("arm64-exe", {"exe_bytes": self.make_pe_bytes(machine=0xAA64)}),
            ("bad-logo-size", {"sizes": (50, 150, 32)}),
            ("wrong-arch-manifest", {"xml_text": make_manifest_xml(arch="arm64")}),
        ):
            with self.subTest(label=label):
                bad_zip = self.make_msix_zip(self.root / f"bad-{label}.msix", **kwargs)
                with self.assertRaises(AssertionError):
                    checks.verify_msix_archive(bad_zip, expect_signed=True)

    def test_flip_one_byte_in_zip_member_changes_exactly_one_byte(self):
        src = self.make_msix_zip(self.root / "orig.msix")
        dst = self.root / "altered.msix"
        offset = checks.flip_one_byte_in_zip_member(src, dst, "yard.exe")
        orig = src.read_bytes()
        mod = dst.read_bytes()
        self.assertEqual(len(orig), len(mod))
        diffs = [i for i, (a, b) in enumerate(zip(orig, mod)) if a != b]
        self.assertEqual(diffs, [offset])
        # ZIP directory and manifest stay readable after flipping payload byte.
        with zipfile.ZipFile(dst, "r") as zf:
            self.assertIn("AppxManifest.xml", zf.namelist())
            self.assertIn("AppxSignature.p7x", zf.namelist())

        with self.assertRaises(AssertionError):
            checks.flip_one_byte_in_zip_member(src, dst, "missing.exe")

    def test_verify_packed_msix_sideload_and_store_and_regressions(self):
        source = self.make_fake_source()
        temp_root = self.root / "pack-root"
        config, _, icon = checks.prepare_config(source, temp_root / "cfg", checks.PREVIEW_EXTRA_TOML)
        clean_tmp = self.root / "clean-signing-tmp"
        clean_tmp.mkdir()
        thumbprint = "0123456789ABCDEF0123456789ABCDEF01234567"
        password = "super-secret-msix-password-9918"
        pfx_b64 = base64.b64encode(b"fake-pfx-payload-bytes").decode("ascii")
        labeled_secrets = (
            ("signing password", password),
            ("base64 PFX", pfx_b64),
            ("certificate thumbprint", thumbprint),
            ("certificate thumbprint (lower)", thumbprint.lower()),
        )

        def pack_stdout(steps, package, digest):
            symbols = package.parent / "yard-0.1.0-windows-x86_64-symbols"
            symbols.mkdir()
            (symbols / "yard.pdb").write_bytes(b"test pdb")
            return "\n".join(["stages", *steps, f"sha256 {digest}", str(package), str(symbols)]) + "\n"

        # Sideload pass
        out_side = temp_root / "out-sideload"
        msix_side = self.make_msix_zip(out_side / "yard-0.1.0-x64.msix", include_signature=True)
        sha_side = hashlib.sha256(msix_side.read_bytes()).hexdigest()
        side_run = {
            "returncode": 0,
            "stdout": pack_stdout(checks.PACK_SIDELOAD_STEPS, msix_side, sha_side),
            "stderr": "   Compiling yard v0.1.0\n    Finished `release` profile\n",
            "lifecycle": self.pack_lifecycle(config, profile="sideload"),
            "xtask_log": "2026-12-14T00:00:00Z INFO  [yard_log::diagnostic_log] xtask 0.1.0 (dev.yard.xtask) starting\n",
        }
        xml_text, exe, path, summary = checks.verify_packed_msix(
            side_run,
            profile="sideload",
            config=config,
            icon_path=icon,
            out_dir=out_side,
            temp_root=temp_root,
            signature_info={"status": "Valid", "type": "Authenticode", "signer": thumbprint},
            expected_thumbprint=thumbprint,
            labeled_secrets=labeled_secrets,
            signing_temp_dir=clean_tmp,
        )
        self.assertIn("<Package", xml_text)
        self.assertEqual(exe, "yard.exe")
        self.assertEqual(path, msix_side)
        self.assertIn("Authenticode=Valid", summary)

        # Store pass
        out_store = temp_root / "out-store"
        msix_store = self.make_msix_zip(out_store / "yard-0.1.0-x64.msix", include_signature=False)
        sha_store = hashlib.sha256(msix_store.read_bytes()).hexdigest()
        store_run = {
            "returncode": 0,
            "stdout": pack_stdout(checks.PACK_STORE_STEPS, msix_store, sha_store),
            "stderr": "    Finished `release` profile\n",
            "lifecycle": self.pack_lifecycle(config, profile="store"),
            "xtask_log": "2026-12-14T00:00:00Z INFO  [yard_log::diagnostic_log] xtask 0.1.0 (dev.yard.xtask) starting\n",
        }
        _, _, _, store_summary = checks.verify_packed_msix(
            store_run,
            profile="store",
            config=config,
            icon_path=icon,
            out_dir=out_store,
            temp_root=temp_root,
            signature_info={"status": "NotSigned", "type": "None", "signer": ""},
            signing_temp_dir=clean_tmp,
        )
        self.assertIn("Authenticode=NotSigned", store_summary)

        # Sideload regressions (including secret leak redaction in exception messages)
        for scenario in (
            "nonzero-exit",
            "sha-mismatch",
            "extra-out-file",
            "missing-pdb",
            "extra-symbol",
            "pdb-in-msix",
            "wrong-symbols-line",
            "missing-verify-step",
            "reordered-steps",
            "trace-warn",
            "leaked-password-stderr",
            "leaked-pfx-b64-lifecycle",
            "leaked-pfx-path-xtask-log",
            "leaked-thumbprint-lower-stderr",
            "leaked-publisher-lifecycle",
            "leftover-signing-temp",
            "sig-not-valid",
            "sig-wrong-thumbprint",
        ):
            with self.subTest(scenario=scenario):
                case_out = self.root / f"pack-neg-{scenario}"
                c_msix = self.make_msix_zip(case_out / "yard-0.1.0-x64.msix", include_signature=True)
                if scenario == "pdb-in-msix":
                    with zipfile.ZipFile(c_msix, "a") as archive:
                        archive.writestr("private/symbols.PDB", b"forbidden")
                c_sha = hashlib.sha256(c_msix.read_bytes()).hexdigest()
                run = {
                    **side_run,
                    "stdout": pack_stdout(checks.PACK_SIDELOAD_STEPS, c_msix, c_sha),
                }
                sig = {"status": "Valid", "type": "Authenticode", "signer": thumbprint}
                s_tmp = clean_tmp
                if scenario == "nonzero-exit":
                    run["returncode"] = 1
                elif scenario == "sha-mismatch":
                    run["stdout"] = run["stdout"].replace(c_sha, "0" * 64)
                elif scenario == "missing-pdb":
                    (case_out / "yard-0.1.0-windows-x86_64-symbols/yard.pdb").unlink()
                elif scenario == "extra-symbol":
                    (case_out / "yard-0.1.0-windows-x86_64-symbols/extra.pdb").touch()
                elif scenario == "wrong-symbols-line":
                    run["stdout"] += "unexpected\n"
                elif scenario == "extra-out-file":
                    (case_out / "extra.txt").write_text("stray", encoding="utf-8")
                elif scenario == "missing-verify-step":
                    run["lifecycle"] = self.pack_lifecycle(
                        config, profile="sideload", steps=("build", "manifest", "assets", "pack", "sign", "publish")
                    )
                elif scenario == "reordered-steps":
                    run["lifecycle"] = self.pack_lifecycle(
                        config, profile="sideload", steps=("build", "manifest", "assets", "sign", "pack", "verify", "publish")
                    )
                elif scenario == "trace-warn":
                    run["lifecycle"] = self.pack_lifecycle(
                        config,
                        profile="sideload",
                        extra_records=[{
                            "kind": "line", "t": 99, "group": 1, "level": "WARN",
                            "target": "xtask", "message": "warn", "fields": {},
                        }],
                    )
                elif scenario == "leaked-password-stderr":
                    run["stderr"] += f"oops {password}\n"
                elif scenario == "leaked-pfx-b64-lifecycle":
                    run["lifecycle"] = self.pack_lifecycle(
                        config,
                        profile="sideload",
                        extra_records=[{
                            "kind": "line", "t": 99, "group": 1, "level": "DEBUG",
                            "target": "xtask", "message": pfx_b64, "fields": {},
                        }],
                    )
                elif scenario == "leaked-pfx-path-xtask-log":
                    run["xtask_log"] += "2026-12-14T00:00:01Z INFO [xtask] xtask-signing-abc123\n"
                elif scenario == "leaked-thumbprint-lower-stderr":
                    run["stderr"] += f"thumb={thumbprint.lower()}\n"
                elif scenario == "leaked-publisher-lifecycle":
                    run["lifecycle"] = self.pack_lifecycle(
                        config,
                        profile="sideload",
                        extra_records=[{
                            "kind": "line", "t": 99, "group": 1, "level": "DEBUG",
                            "target": "xtask", "message": checks.PLANTED_PUB_TOKEN, "fields": {},
                        }],
                    )
                elif scenario == "leftover-signing-temp":
                    s_tmp = self.root / "dirty-signing-tmp"
                    (s_tmp / "xtask-signing-leftover").mkdir(parents=True, exist_ok=True)
                elif scenario == "sig-not-valid":
                    sig["status"] = "UnknownError"
                elif scenario == "sig-wrong-thumbprint":
                    sig["signer"] = "F" * 40

                with self.assertRaises(AssertionError) as ctx:
                    checks.verify_packed_msix(
                        run,
                        profile="sideload",
                        config=config,
                        icon_path=icon,
                        out_dir=case_out,
                        temp_root=temp_root,
                        signature_info=sig,
                        expected_thumbprint=thumbprint,
                        labeled_secrets=labeled_secrets,
                        signing_temp_dir=s_tmp,
                    )
                # Secrets must never be echoed into AssertionError text.
                self.assertNotIn(password, str(ctx.exception))
                self.assertNotIn(pfx_b64, str(ctx.exception))
                self.assertNotIn(thumbprint, str(ctx.exception))
                self.assertNotIn(thumbprint.lower(), str(ctx.exception))

        # Store rejects sign/verify steps or signed status.
        for bad_store in ("sign-in-trace", "verify-in-stdout", "signed-status"):
            with self.subTest(bad_store=bad_store):
                run = dict(store_run)
                sig = {"status": "NotSigned", "type": "None", "signer": ""}
                if bad_store == "sign-in-trace":
                    run["lifecycle"] = self.pack_lifecycle(config, profile="sideload")
                elif bad_store == "verify-in-stdout":
                    run["stdout"] = "verify\n" + run["stdout"]
                elif bad_store == "signed-status":
                    sig = {"status": "Valid", "type": "Authenticode", "signer": thumbprint}
                with self.assertRaises(AssertionError):
                    checks.verify_packed_msix(
                        run,
                        profile="store",
                        config=config,
                        icon_path=icon,
                        out_dir=out_store,
                        temp_root=temp_root,
                        signature_info=sig,
                        signing_temp_dir=clean_tmp,
                    )

    def test_verify_altered_msix_checks_unaltered_and_tampered(self):
        thumb = "0123456789ABCDEF0123456789ABCDEF01234567"
        ok = checks.verify_altered_msix(
            unaltered_sig={"status": "Valid", "signer": thumb},
            unaltered_verify_code=0,
            altered_sig={"status": "HashMismatch", "signer": thumb},
            altered_verify_code=1,
            expected_thumbprint=thumb,
        )
        self.assertIn("HashMismatch", ok)

        for label, overrides in (
            ("unaltered-invalid", {"unaltered_sig": {"status": "UnknownError", "signer": thumb}}),
            ("unaltered-wrong-thumb", {"unaltered_sig": {"status": "Valid", "signer": "A" * 40}}),
            ("unaltered-signtool-fail", {"unaltered_verify_code": 1}),
            ("altered-signtool-pass", {"altered_verify_code": 0}),
            ("altered-still-valid", {"altered_sig": {"status": "Valid", "signer": thumb}}),
            ("altered-not-signed", {"altered_sig": {"status": "NotSigned", "signer": ""}}),
        ):
            with self.subTest(label=label):
                params = {
                    "unaltered_sig": {"status": "Valid", "signer": thumb},
                    "unaltered_verify_code": 0,
                    "altered_sig": {"status": "HashMismatch", "signer": thumb},
                    "altered_verify_code": 1,
                    "expected_thumbprint": thumb,
                    **overrides,
                }
                with self.assertRaises(AssertionError):
                    checks.verify_altered_msix(**params)

    def test_find_signtool_picks_highest_sdk_version(self):
        pf86 = self.root / "pf86-sign"
        for ver in ("10.0.19041.0", "10.0.26100.0", "10.0.22621.0"):
            tool = pf86 / "Windows Kits" / "10" / "bin" / ver / "x64" / "signtool.exe"
            tool.parent.mkdir(parents=True, exist_ok=True)
            tool.write_bytes(b"")
        found = checks.find_signtool({"PATH": "", "ProgramFiles(x86)": str(pf86)})
        self.assertEqual(found, pf86 / "Windows Kits/10/bin/10.0.26100.0/x64/signtool.exe")

    def test_run_powershell_strips_psmodulepath_and_uses_temp_files(self):
        win_root = self.root / "Windows"
        ps = win_root / "System32/WindowsPowerShell/v1.0/powershell.exe"
        ps.parent.mkdir(parents=True, exist_ok=True)
        ps.write_bytes(b"")
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = list(cmd)
            captured["env"] = dict(kwargs["env"])
            script_path = Path(cmd[cmd.index("-File") + 1])
            captured["script_path"] = script_path
            captured["script_bytes"] = script_path.read_bytes()
            input_path_str = captured["env"].get("MSIX_TEST_INPUT_JSON")
            if input_path_str:
                input_path = Path(input_path_str)
                captured["input_path"] = input_path
                captured["input_data"] = json.loads(input_path.read_text(encoding="utf-8"))
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with patch.object(checks.subprocess, "run", side_effect=fake_run):
            checks.run_powershell(
                "Write-Output 'ok'\n",
                extra_env={"MSIX_TEST_FILE": "sample.msix"},
                env={
                    "SystemRoot": str(win_root),
                    "PSModulePath": "C:\\pwsh7\\Modules",
                    "MSIX_TEST_INPUT_JSON": "stale.json",
                },
            )
        self.assertEqual(captured["cmd"][0], str(ps))
        self.assertNotIn("-EncodedCommand", captured["cmd"])
        self.assertIn("-ExecutionPolicy", captured["cmd"])
        self.assertEqual(
            captured["cmd"][captured["cmd"].index("-ExecutionPolicy") + 1],
            "Bypass",
        )
        self.assertIn("-File", captured["cmd"])
        self.assertTrue(captured["script_bytes"].startswith(b"\xef\xbb\xbf"))
        self.assertEqual(
            captured["script_bytes"].decode("utf-8-sig"),
            "Write-Output 'ok'\n",
        )
        self.assertNotIn("PSModulePath", captured["env"])
        self.assertNotIn("MSIX_TEST_INPUT_JSON", captured["env"])
        self.assertEqual(captured["env"]["MSIX_TEST_FILE"], "sample.msix")
        self.assertFalse(captured["script_path"].exists())

        captured.clear()
        with patch.object(checks.subprocess, "run", side_effect=fake_run):
            checks.run_powershell(
                "Write-Output 'ok'\n",
                env={"SystemRoot": str(win_root)},
                json_input={"keys": [r"HKCU\Software\Classes\yard"]},
            )
        self.assertEqual(captured["input_data"], {"keys": [r"HKCU\Software\Classes\yard"]})
        self.assertFalse(captured["script_path"].exists())
        self.assertFalse(captured["input_path"].exists())

    def test_sideload_and_altered_cases_always_remove_cert_even_on_failure(self):
        source = self.make_fake_source()
        shared_tmp = self.root / "shared-cleanup"
        results = self.root / "results-cleanup"
        config, _, icon = checks.prepare_config(source, shared_tmp / "cfg", checks.PREVIEW_EXTRA_TOML)
        thumb = "11223344556677889900AABBCCDDEEFF00112233"
        removed = []

        def fake_create(subject, pfx_path, cer_path, password):
            Path(pfx_path).write_bytes(b"mock-pfx-secret-bytes")
            Path(cer_path).write_bytes(b"mock-cer-public-bytes")
            return thumb

        def fake_xtask(*args, **kwargs):
            # Secrets passed to bundle command only, never leaked to os.environ.
            self.assertIn("WINDOWS_CERTIFICATE", kwargs["extra_env"])
            self.assertIn("WINDOWS_CERTIFICATE_PASSWORD", kwargs["extra_env"])
            return {
                "returncode": 1,
                "stdout": "",
                "stderr": f"simulated failure {kwargs['extra_env']['WINDOWS_CERTIFICATE_PASSWORD']}\n",
                "lifecycle": "",
                "xtask_log": "",
            }

        with (
            patch.object(checks, "create_and_trust_test_cert", side_effect=fake_create),
            patch.object(checks, "run_xtask_windows", side_effect=fake_xtask),
            patch.object(checks, "remove_cert_from_all_stores", side_effect=removed.append),
        ):
            artifact = checks.run_pack_sideload_case(
                source,
                results,
                self.root / "target",
                shared_tmp=shared_tmp,
                config=config,
                icon_copy=icon,
            )

        self.assertEqual(removed, [thumb])
        self.assertIsNone(artifact["signed_msix"])
        self.assertFalse((shared_tmp / "throwaway-msix.pfx").exists())
        # Even when simulated stderr contained the password, saved logs redact it.
        stderr_saved = (results / "msix-pack-sideload" / "stderr.log").read_text(encoding="utf-8")
        self.assertIn("[REDACTED]", stderr_saved)

        # Altered case also removes cert even if signtool verify throws.
        signed_zip = self.make_msix_zip(shared_tmp / "signed-package.msix", include_signature=True)
        removed.clear()
        with (
            patch.object(checks, "find_signtool", return_value=Path("signtool.exe")),
            patch.object(checks, "trust_public_cert"),
            patch.object(checks, "read_authenticode_signature", side_effect=RuntimeError("boom")),
            patch.object(checks, "remove_cert_from_all_stores", side_effect=removed.append),
        ):
            checks.run_altered_refused_case(
                results,
                shared_tmp=shared_tmp,
                sideload_artifact={
                    "signed_msix": signed_zip,
                    "cer_path": shared_tmp / "throwaway-msix.cer",
                    "thumbprint": thumb,
                    "executable": "yard.exe",
                },
            )
        self.assertEqual(removed, [thumb])
        result_txt = (results / "msix-altered-refused" / "result.txt").read_text(encoding="utf-8")
        self.assertTrue(result_txt.startswith("FAIL\n"))

    def make_packaged_startup_records(
        self,
        *,
        packaged=True,
        updates="off",
        extra_startup_fields=None,
        origin="Platform",
        include_update_check=False,
        include_app_identity=False,
        system_autostart=False,
        include_unavailable_autostart=True,
        include_window_open=True,
        extra_records=(),
    ):
        startup_fields = {"packaged": packaged, "updates": updates}
        if extra_startup_fields:
            startup_fields.update(extra_startup_fields)
        records = [
            {"kind": "run-start", "t": 1, "name": "yard", "version": "0.1.0", "os": "windows"},
            {"kind": "group-start", "t": 2, "id": 1, "parent": None, "name": "app-startup", "fields": {}},
            {"kind": "group-start", "t": 3, "id": 2, "parent": 1, "name": "paths-resolve", "fields": {}},
            {
                "kind": "line", "t": 4, "group": 2, "level": "DEBUG",
                "target": "yard_paths::directories", "message": "resolved",
                "fields": {"origin": origin, "variable": "YARD_HOME"},
            },
            {"kind": "group-end", "t": 5, "id": 2, "outcome": "success"},
            {"kind": "group-start", "t": 6, "id": 3, "parent": 1, "name": "app-init", "fields": {}},
            {
                "kind": "line", "t": 7, "group": 3, "level": "DEBUG",
                "target": "yard_app::startup", "message": "",
                "fields": startup_fields,
            },
        ]
        if include_app_identity:
            records.append({
                "kind": "line", "t": 8, "group": 3, "level": "DEBUG",
                "target": "yard_app::startup", "message": "app identity set",
                "fields": {"identifier": "vn.risotech.yard", "name": "yard"},
            })
        if system_autostart:
            records.append({
                "kind": "line", "t": 9, "group": 3, "level": "DEBUG",
                "target": "yard_app::startup", "message": "set the system autostart backend",
                "fields": {},
            })
        if include_unavailable_autostart:
            records.append({
                "kind": "line", "t": 10, "group": 3, "level": "DEBUG",
                "target": "yard_app::startup", "message": "set the unavailable autostart backend",
                "fields": {},
            })
        records.append({"kind": "group-end", "t": 11, "id": 3, "outcome": "success"})
        if include_window_open:
            records.append({"kind": "group-start", "t": 12, "id": 4, "parent": 1, "name": "window-open", "fields": {}})
            records.append({"kind": "group-end", "t": 13, "id": 4, "outcome": "success"})
        if include_update_check:
            records.append({"kind": "group-start", "t": 14, "id": 5, "parent": 1, "name": "update-check", "fields": {}})
            records.append({"kind": "group-end", "t": 15, "id": 5, "outcome": "success"})
        records.extend(extra_records)
        records.append({"kind": "group-start", "t": 90, "id": 90, "parent": None, "name": "window-close", "fields": {}})
        records.append({"kind": "group-end", "t": 91, "id": 90, "outcome": "success"})
        records.append({"kind": "run-end", "t": 99})
        return records

    def test_build_pack_extra_toml_keeps_update_url_top_level(self):
        source = self.make_fake_source()
        feed_url = "https://127.0.0.1:45123/planted-msix-feed-92417/latest.json"
        config_path, full_text, _ = checks.prepare_config(
            source, self.root / "cfg-update", checks.build_pack_extra_toml(feed_url)
        )
        parsed = tomllib.loads(full_text)
        self.assertEqual(parsed["update_url"], feed_url)
        self.assertEqual(parsed["release"]["windows"]["msix"]["identity_name"], checks.TEST_IDENTITY)
        self.assertEqual(len(parsed["file_types"]), 1)
        self.assertEqual(config_path.name, "product.toml")

    def test_local_feed_server_records_connections_and_stops_cleanly(self):
        with checks.LocalFeedServer() as server:
            self.assertTrue(server.url.startswith("https://127.0.0.1:"))
            self.assertIn(checks.PLANTED_FEED_TOKEN, server.url)
            self.assertEqual(server.snapshot(), [])
            with socket.create_connection(("127.0.0.1", server.port), timeout=2.0) as sock:
                sock.sendall(b"GET / HTTP/1.1\r\n\r\n")
            for _ in range(20):
                if server.snapshot():
                    break
                checks.time.sleep(0.05)
            self.assertEqual(len(server.snapshot()), 1)

    def test_verify_installed_package_checks_identity_version_arch_and_fields(self):
        good = {
            "Name": checks.TEST_IDENTITY,
            "Version": checks.TEST_VERSION,
            "Architecture": "X64",
            "Publisher": checks.TEST_PUBLISHER,
            "PackageFullName": f"{checks.TEST_IDENTITY}_{checks.TEST_VERSION}_x64__abc123",
            "PackageFamilyName": f"{checks.TEST_IDENTITY}_abc123",
            "InstallLocation": r"C:\Program Files\WindowsApps\Contoso.YardMsixPreview_1.2.3.0_x64__abc123",
            "Status": "Ok",
        }
        info = checks.verify_installed_package([good])
        self.assertEqual(info["package_family_name"], f"{checks.TEST_IDENTITY}_abc123")

        for label, pkgs in (
            ("empty", []),
            ("two", [good, good]),
            ("wrong-name", [{**good, "Name": "Other.App"}]),
            ("wrong-version", [{**good, "Version": "0.1.0.0"}]),
            ("wrong-arch", [{**good, "Architecture": "Arm64"}]),
            ("wrong-pub", [{**good, "Publisher": "CN=Other"}]),
            ("missing-pfn", [{**good, "PackageFamilyName": ""}]),
            ("missing-install", [{**good, "InstallLocation": ""}]),
        ):
            with self.subTest(label=label):
                with self.assertRaises(AssertionError):
                    checks.verify_installed_package(pkgs)

    def test_snapshot_and_install_location_unchanged_detects_writes(self):
        install = self.root / "install-dir"
        (install / "Assets").mkdir(parents=True)
        (install / "AppxManifest.xml").write_text("<Package/>", encoding="utf-8")
        (install / "Assets/icon-50.png").write_bytes(b"png")
        before = checks.snapshot_directory(install)
        self.assertEqual(checks.verify_install_location_unchanged(before, checks.snapshot_directory(install)), len(before))

        extra = install / "unexpected.dat"
        extra.write_text("wrote inside install dir", encoding="utf-8")
        with self.assertRaises(AssertionError):
            checks.verify_install_location_unchanged(before, checks.snapshot_directory(install))
        extra.unlink()

        (install / "AppxManifest.xml").write_text("<Package modified='1'/>", encoding="utf-8")
        with self.assertRaises(AssertionError):
            checks.verify_install_location_unchanged(before, checks.snapshot_directory(install))

    def test_verify_redirected_package_data_requires_logs_and_data_outside_install_dir(self):
        install = self.root / "WindowsApps/Pkg"
        install.mkdir(parents=True)
        cache = self.root / "LocalAppData/Packages/PkgFam/LocalCache"
        logs = cache / "Local/yard/logs"
        logs.mkdir(parents=True)
        (logs / "lifecycle.jsonl").write_text('{"kind":"run-start"}\n', encoding="utf-8")
        (logs / "yard.log").write_text("INFO starting\n", encoding="utf-8")
        roaming = cache / "Roaming/yard"
        roaming.mkdir(parents=True)
        (roaming / "settings.schema.json").write_text("{}\n", encoding="utf-8")

        found = checks.verify_redirected_package_data(cache, install)
        self.assertIn("Roaming/yard/settings.schema.json", found["data_files"])

        # Missing settings/data files fails even when logs exist.
        (roaming / "settings.schema.json").unlink()
        with self.assertRaises(AssertionError):
            checks.verify_redirected_package_data(cache, install)
        (cache / "Local/yard/session.json").write_text("{}\n", encoding="utf-8")
        found2 = checks.verify_redirected_package_data(cache, install)
        self.assertIn("Local/yard/session.json", found2["data_files"])

        # Missing lifecycle.jsonl fails.
        (logs / "lifecycle.jsonl").unlink()
        with self.assertRaises(AssertionError):
            checks.verify_redirected_package_data(cache, install)

        # Redirected cache inside install directory fails.
        with self.assertRaises(AssertionError):
            checks.verify_redirected_package_data(install / "LocalCache", install)

    def test_verify_packaged_startup_trace_checks_fields_errors_and_leaks(self):
        clean_log = "2026-12-14T00:00:00Z INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n"
        good_trace = jsonl(self.make_packaged_startup_records())
        checks.verify_packaged_startup_trace(
            good_trace, clean_log, forbidden_markers=(checks.PLANTED_FEED_TOKEN,)
        )

        # Known YARD#2 close-time error after window-close is tolerated.
        close_err_records = self.make_packaged_startup_records()
        close_err_records.insert(-1, {
            "kind": "line", "t": 92, "group": 90, "level": "ERROR",
            "target": "gpui::window",
            "message": "handling active status change for window WindowId(1v1): window not found",
            "fields": {},
        })
        close_err_log = (
            clean_log
            + "2026-12-14T00:00:09Z ERROR [gpui/src/window.rs:123] "
            + "handling active status change for window WindowId(1v1): window not found\n"
        )
        checks.verify_packaged_startup_trace(jsonl(close_err_records), close_err_log)

        bad_cases = (
            ("unpackaged", {"packaged": False}, clean_log),
            ("updates-feed", {"updates": "feed"}, clean_log),
            ("extra-field", {"extra_startup_fields": {"url": "https://x"}}, clean_log),
            ("update-check", {"include_update_check": True}, clean_log),
            ("app-identity", {"include_app_identity": True}, clean_log),
            ("system-autostart", {"system_autostart": True}, clean_log),
            ("no-unavail-autostart", {"include_unavailable_autostart": False}, clean_log),
            ("no-window-open", {"include_window_open": False}, clean_log),
            ("home-origin", {"origin": "Home"}, clean_log),
            (
                "pre-close-yard2-error",
                {
                    "extra_records": [{
                        "kind": "line", "t": 20, "group": 1, "level": "ERROR",
                        "target": "gpui::window",
                        "message": "handling active status change for window WindowId(1v1): window not found",
                        "fields": {},
                    }]
                },
                clean_log,
            ),
            (
                "unexpected-log-error",
                {},
                clean_log + "2026-12-14T00:00:02Z ERROR [yard_app] unexpected boom\n",
            ),
            (
                "leaked-feed-token",
                {},
                clean_log + f"2026-12-14T00:00:02Z INFO [yard_app] {checks.PLANTED_FEED_TOKEN}\n",
            ),
        )
        for label, kwargs, log_text in bad_cases:
            with self.subTest(label=label):
                trace = jsonl(self.make_packaged_startup_records(**kwargs))
                with self.assertRaises(AssertionError):
                    checks.verify_packaged_startup_trace(
                        trace, log_text, forbidden_markers=(checks.PLANTED_FEED_TOKEN,)
                    )

    def test_verify_open_url_and_file_traces_checks_cold_and_warm_and_redaction(self):
        clean_log = "2026-12-14T00:00:00Z INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n"

        def build_session1(*, cold_scheme="yard", cold_host=None, warm_url=True, warm_file=True):
            extra = [
                {"kind": "group-start", "t": 20, "id": 20, "parent": 1, "name": "urls-handover", "fields": {}},
                {"kind": "line", "t": 21, "group": 20, "level": "DEBUG", "target": "yard_shell", "message": "handed over", "fields": {"count": 1}},
                {"kind": "group-start", "t": 22, "id": 21, "parent": 20, "name": "urls-open", "fields": {"count": 1}},
                {
                    "kind": "group-start", "t": 23, "id": 22, "parent": 21, "name": "url-open",
                    "fields": {"scheme": cold_scheme, **({"host": cold_host} if cold_host else {})},
                },
                {"kind": "line", "t": 24, "group": 22, "level": "INFO", "target": "yard_shell", "message": "refused", "fields": {"reason": "no such extension"}},
                {"kind": "group-end", "t": 25, "id": 22, "outcome": "success"},
                {"kind": "group-end", "t": 26, "id": 21, "outcome": "success"},
                {"kind": "group-end", "t": 27, "id": 20, "outcome": "success"},
            ]
            if warm_url:
                extra.extend([
                    {"kind": "group-start", "t": 30, "id": 30, "parent": 1, "name": "instance-request", "fields": {}},
                    {"kind": "line", "t": 31, "group": 30, "level": "DEBUG", "target": "yard_shell::instance", "message": "received", "fields": {"urls": 1, "paths": 0}},
                    {"kind": "group-start", "t": 32, "id": 31, "parent": 30, "name": "urls-open", "fields": {"count": 1}},
                    {"kind": "group-start", "t": 33, "id": 32, "parent": 31, "name": "url-open", "fields": {"scheme": "yard"}},
                    {"kind": "line", "t": 34, "group": 32, "level": "INFO", "target": "yard_shell", "message": "refused", "fields": {"reason": "no such extension"}},
                    {"kind": "group-end", "t": 35, "id": 32, "outcome": "success"},
                    {"kind": "group-end", "t": 36, "id": 31, "outcome": "success"},
                    {"kind": "group-end", "t": 37, "id": 30, "outcome": "success"},
                ])
            if warm_file:
                extra.extend([
                    {"kind": "group-start", "t": 40, "id": 40, "parent": 1, "name": "instance-request", "fields": {}},
                    {"kind": "line", "t": 41, "group": 40, "level": "DEBUG", "target": "yard_shell::instance", "message": "received", "fields": {"urls": 0, "paths": 1}},
                    {"kind": "group-start", "t": 42, "id": 41, "parent": 40, "name": "files-open", "fields": {"count": 1}},
                    {"kind": "group-start", "t": 43, "id": 42, "parent": 41, "name": "file-open", "fields": {}},
                    {"kind": "line", "t": 44, "group": 42, "level": "INFO", "target": "yard_shell", "message": "refused", "fields": {"reason": "no handler"}},
                    {"kind": "group-end", "t": 45, "id": 42, "outcome": "success"},
                    {"kind": "group-end", "t": 46, "id": 41, "outcome": "success"},
                    {"kind": "group-end", "t": 47, "id": 40, "outcome": "success"},
                ])
            return jsonl(self.make_packaged_startup_records(extra_records=extra))

        def build_session2(*, include_files_ready=True, include_instance_req=False):
            extra = []
            if include_files_ready:
                extra.extend([
                    {"kind": "group-start", "t": 20, "id": 50, "parent": 1, "name": "files-ready", "fields": {"count": 1}},
                    {"kind": "line", "t": 21, "group": 50, "level": "DEBUG", "target": "yard_shell", "message": "handing over", "fields": {}},
                    {"kind": "group-start", "t": 22, "id": 51, "parent": 50, "name": "file-open", "fields": {}},
                    {"kind": "line", "t": 23, "group": 51, "level": "INFO", "target": "yard_shell", "message": "refused", "fields": {"reason": "no handler"}},
                    {"kind": "group-end", "t": 24, "id": 51, "outcome": "success"},
                    {"kind": "group-end", "t": 25, "id": 50, "outcome": "success"},
                ])
            if include_instance_req:
                extra.append({"kind": "group-start", "t": 26, "id": 52, "parent": 1, "name": "instance-request", "fields": {}})
            return jsonl(self.make_packaged_startup_records(extra_records=extra))

        ok = checks.verify_open_url_and_file_traces(
            build_session1(), clean_log, build_session2(), clean_log
        )
        self.assertIn("Cold URL", ok)
        self.assertIn("warm file", ok)

        for label, s1, l1, s2, l2 in (
            ("wrong-scheme", build_session1(cold_scheme="other"), clean_log, build_session2(), clean_log),
            ("leaked-url-host", build_session1(cold_host=checks.TEST_URL_OPEN_HOST), clean_log, build_session2(), clean_log),
            ("missing-warm-url", build_session1(warm_url=False), clean_log, build_session2(), clean_log),
            ("missing-warm-file", build_session1(warm_file=False), clean_log, build_session2(), clean_log),
            ("missing-cold-file", build_session1(), clean_log, build_session2(include_files_ready=False), clean_log),
            ("unexpected-req-session2", build_session1(), clean_log, build_session2(include_instance_req=True), clean_log),
            ("leaked-warm-filename", build_session1(), clean_log + checks.WARM_FILE_NAME + "\n", build_session2(), clean_log),
            ("leaked-cold-filename", build_session1(), clean_log, build_session2(), clean_log + checks.COLD_FILE_NAME + "\n"),
        ):
            with self.subTest(label=label):
                with self.assertRaises(AssertionError):
                    checks.verify_open_url_and_file_traces(s1, l1, s2, l2)

    def test_summarize_installed_registrations_captures_exact_keys_and_never_fails_on_missing_registry(self):
        full_name = f"{checks.TEST_IDENTITY}_1.2.3.0_x64__abc123"
        proto_key = (
            r"HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
            r"\PackageRepository\Extensions\windows.protocol\yard\AppXproto123"
        )
        proto_progid_key = r"HKCU\Software\Classes\AppXproto123"
        ext1_key = (
            r"HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
            r"\PackageRepository\Extensions\windows.fileTypeAssociation\.yardnote\AppXfile456"
        )
        ext2_key = (
            r"HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
            r"\PackageRepository\Extensions\windows.fileTypeAssociation\.ynote\AppXfile456"
        )
        file_progid_key = r"HKCU\Software\Classes\AppXfile456"
        repo_key = (
            r"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows"
            rf"\CurrentVersion\AppModel\Repository\Packages\{full_name}"
        )

        # Shape 1: Windows 11 / Server 2025 PackageRepository\Extensions + HKCU\Software\Classes\AppX*.
        pkg_repo_shape = {
            "packages": [full_name],
            "manifest_protocols": ["yard"],
            "manifest_file_types": [".yardnote", ".ynote"],
            "protocol_contract_exists": False,
            "protocol_contract_keys": [],
            "file_contract_exists": False,
            "file_contract_keys": [],
            "repo_package_key_exists": True,
            "repo_package_keys": [repo_key],
            "scheme": {
                "key_exists": True,
                "registered_to_package": True,
                "existing_keys": [
                    r"HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
                    r"\PackageRepository\Extensions\windows.protocol\yard"
                ],
                "matched_keys": [proto_key, proto_progid_key],
                "matched_progids": ["AppXproto123"],
            },
            "extensions": {
                ".yardnote": {
                    "key_exists": True,
                    "registered_to_package": True,
                    "existing_keys": [ext1_key.rsplit("\\", 1)[0]],
                    "matched_keys": [ext1_key, file_progid_key],
                    "matched_progids": ["AppXfile456"],
                },
                ".ynote": {
                    "key_exists": True,
                    "registered_to_package": True,
                    "existing_keys": [ext2_key.rsplit("\\", 1)[0]],
                    "matched_keys": [ext2_key, file_progid_key],
                    "matched_progids": ["AppXfile456"],
                },
            },
            "appx_progids_for_package": ["AppXfile456", "AppXproto123"],
            "appx_progid_keys": [file_progid_key, proto_progid_key],
        }
        obs1 = checks.summarize_installed_registrations(pkg_repo_shape)
        self.assertTrue(obs1["all_registry_observed"])
        self.assertTrue(obs1["manifest_scheme_ok"])
        self.assertTrue(obs1["manifest_extensions_ok"])
        self.assertIn(proto_key, obs1["scheme_registry_keys"])
        self.assertIn(proto_progid_key, obs1["observed_keys"])
        self.assertIn(ext1_key, obs1["observed_keys"])
        self.assertIn(repo_key, obs1["observed_keys"])
        self.assertEqual(obs1["observed_progids"], ["AppXfile456", "AppXproto123"])
        self.assertIn(proto_key, obs1["summary"])

        # Shape 2: HKCU\Software\Classes\<scheme> pointing to AppX* + HKCR ContractId.
        scheme_key = r"HKCU\Software\Classes\yard"
        file_contract_key = rf"HKCR\Extensions\ContractId\Windows.File\PackageId\{full_name}"
        hkcu_shape = {
            "packages": [full_name],
            "manifest_protocols": ["yard"],
            "manifest_file_types": [".yardnote", ".ynote"],
            "protocol_contract_exists": False,
            "protocol_contract_keys": [],
            "file_contract_exists": True,
            "file_contract_keys": [file_contract_key],
            "repo_package_key_exists": False,
            "repo_package_keys": [],
            "scheme": {
                "key_exists": True,
                "registered_to_package": True,
                "existing_keys": [scheme_key],
                "matched_keys": [scheme_key, proto_progid_key],
                "matched_progids": ["AppXproto123"],
            },
            "extensions": {
                ".yardnote": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
                ".ynote": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
            },
            "appx_progids_for_package": ["AppXproto123"],
            "appx_progid_keys": [proto_progid_key],
        }
        obs2 = checks.summarize_installed_registrations(hkcu_shape)
        self.assertTrue(obs2["all_registry_observed"])
        self.assertIn(scheme_key, obs2["scheme_registry_keys"])
        self.assertIn(file_contract_key, obs2["extension_registry_keys"][".yardnote"])
        self.assertIn(file_contract_key, obs2["observed_keys"])

        # Shape 3 (run 19 shape): package and manifest present, but no registry heuristic matched.
        # Must NOT raise; reports observation cleanly and leaves proof to msix-open-url-and-file.
        manifest_only_shape = {
            "packages": [full_name],
            "manifest_protocols": ["yard"],
            "manifest_file_types": [".yardnote", ".ynote"],
            "protocol_contract_exists": False,
            "protocol_contract_keys": [],
            "file_contract_exists": False,
            "file_contract_keys": [],
            "repo_package_key_exists": False,
            "repo_package_keys": [],
            "scheme": {"key_exists": False, "registered_to_package": False, "existing_keys": [], "matched_keys": [], "matched_progids": []},
            "extensions": {
                ".yardnote": {"key_exists": False, "registered_to_package": False, "existing_keys": [], "matched_keys": [], "matched_progids": []},
                ".ynote": {"key_exists": False, "registered_to_package": False, "existing_keys": [], "matched_keys": [], "matched_progids": []},
            },
            "appx_progids_for_package": [],
            "appx_progid_keys": [],
        }
        obs3 = checks.summarize_installed_registrations(manifest_only_shape)
        self.assertFalse(obs3["all_registry_observed"])
        self.assertTrue(obs3["package_listed"])
        self.assertTrue(obs3["manifest_scheme_ok"])
        self.assertTrue(obs3["manifest_extensions_ok"])
        self.assertEqual(obs3["observed_keys"], [])
        self.assertIn("msix-open-url-and-file", obs3["summary"])

    def test_wait_for_installed_registrations_retries_async_appearance_and_bounds_timeout(self):
        full_name = f"{checks.TEST_IDENTITY}_1.2.3.0_x64__abc123"
        proto_key = (
            r"HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
            r"\PackageRepository\Extensions\windows.protocol\yard\AppXasync1"
        )
        ext_key = (
            r"HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
            r"\PackageRepository\Extensions\windows.fileTypeAssociation\.yardnote\AppXasync2"
        )
        ext2_key = (
            r"HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
            r"\PackageRepository\Extensions\windows.fileTypeAssociation\.ynote\AppXasync2"
        )
        empty_reg = {
            "packages": [full_name],
            "manifest_protocols": ["yard"],
            "manifest_file_types": [".yardnote", ".ynote"],
            "scheme": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
            "extensions": {
                ".yardnote": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
                ".ynote": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
            },
        }
        ready_reg = {
            "packages": [full_name],
            "manifest_protocols": ["yard"],
            "manifest_file_types": [".yardnote", ".ynote"],
            "scheme": {"key_exists": True, "registered_to_package": True, "matched_keys": [proto_key], "matched_progids": ["AppXasync1"]},
            "extensions": {
                ".yardnote": {"key_exists": True, "registered_to_package": True, "matched_keys": [ext_key], "matched_progids": ["AppXasync2"]},
                ".ynote": {"key_exists": True, "registered_to_package": True, "matched_keys": [ext2_key], "matched_progids": ["AppXasync2"]},
            },
            "appx_progids_for_package": ["AppXasync1", "AppXasync2"],
            "appx_progid_keys": [r"HKCU\Software\Classes\AppXasync1", r"HKCU\Software\Classes\AppXasync2"],
        }

        # Async registration appears on attempt 3.
        now = [0.0]
        sleeps = []
        responses = [empty_reg, empty_reg, ready_reg]

        def fake_sleep(dt):
            sleeps.append(dt)
            now[0] += dt

        reg, obs = checks.wait_for_installed_registrations(
            timeout=5.0,
            poll_interval=0.5,
            probe_fn=lambda *a, **kw: responses[len(sleeps)],
            sleep_fn=fake_sleep,
            clock_fn=lambda: now[0],
        )
        self.assertTrue(obs["all_registry_observed"])
        self.assertEqual(obs["attempts"], 3)
        self.assertEqual(len(sleeps), 2)
        self.assertIn(proto_key, obs["observed_keys"])
        self.assertIn("attempts=3", obs["summary"])
        self.assertEqual(reg["packages"], [full_name])

        # Bounded timeout without registry match: returns observation without raising.
        now2 = [0.0]
        sleeps2 = []

        def fake_sleep2(dt):
            sleeps2.append(dt)
            now2[0] += dt

        _, obs_timeout = checks.wait_for_installed_registrations(
            timeout=1.0,
            poll_interval=0.5,
            probe_fn=lambda *a, **kw: empty_reg,
            sleep_fn=fake_sleep2,
            clock_fn=lambda: now2[0],
        )
        self.assertFalse(obs_timeout["all_registry_observed"])
        self.assertEqual(obs_timeout["attempts"], 3)
        self.assertEqual(len(sleeps2), 2)
        self.assertIn("msix-open-url-and-file", obs_timeout["summary"])

    def test_inspect_registrations_passes_expected_keys_and_normalizes_ps51_scalar_arrays(self):
        ps51_payload = {
            "packages": f"{checks.TEST_IDENTITY}_1.2.3.0_x64__abc",
            "manifest_protocols": "yard",
            "manifest_file_types": ".yardnote",
            "protocol_contract_exists": True,
            "protocol_contract_keys": rf"HKCR\Extensions\ContractId\Windows.Protocol\PackageId\{checks.TEST_IDENTITY}_1.2.3.0_x64__abc",
            "file_contract_exists": False,
            "file_contract_keys": None,
            "repo_package_key_exists": False,
            "repo_package_keys": None,
            "scheme": {
                "key_exists": True,
                "registered_to_package": True,
                "existing_keys": r"HKCU\Software\Classes\yard",
                "matched_keys": r"HKCU\Software\Classes\yard",
                "matched_progids": "AppXsingle1",
            },
            "extensions": {
                ".yardnote": {
                    "key_exists": False,
                    "registered_to_package": False,
                    "existing_keys": None,
                    "matched_keys": None,
                    "matched_progids": None,
                }
            },
            "appx_progids_for_package": "AppXsingle1",
            "appx_progid_keys": r"HKCU\Software\Classes\AppXsingle1",
            "reprobed_keys": {
                "key": r"HKCU\Software\Classes\AppXsingle1",
                "exists": False,
                "matches": False,
                "matched_progids": None,
            },
        }

        captured = {}

        def fake_ps(script, *, extra_env=None, env=None, json_input=None):
            captured["script"] = script
            captured["extra_env"] = extra_env
            captured["json_input"] = json_input
            return SimpleNamespace(returncode=0, stdout=json.dumps(ps51_payload), stderr="")

        with patch.object(checks, "run_powershell", side_effect=fake_ps):
            data = checks.inspect_registrations(
                expected_keys=(r"HKCU\Software\Classes\AppXsingle1",),
                expected_progids=("AppXsingle1",),
            )

        self.assertIsNone(captured["extra_env"])
        self.assertEqual(
            captured["json_input"]["expected_keys"],
            [r"HKCU\Software\Classes\AppXsingle1"],
        )
        self.assertEqual(
            captured["json_input"]["expected_progids"],
            ["AppXsingle1"],
        )
        self.assertEqual(data["packages"], [f"{checks.TEST_IDENTITY}_1.2.3.0_x64__abc"])
        self.assertEqual(data["manifest_protocols"], ["yard"])
        self.assertEqual(data["scheme"]["matched_keys"], [r"HKCU\Software\Classes\yard"])
        self.assertEqual(data["scheme"]["matched_progids"], ["AppXsingle1"])
        self.assertEqual(len(data["reprobed_keys"]), 1)
        self.assertEqual(data["reprobed_keys"][0]["matched_progids"], [])

    def test_inspect_registrations_large_key_list_keeps_command_line_and_env_short(self):
        win_root = self.root / "Windows"
        ps = win_root / "System32/WindowsPowerShell/v1.0/powershell.exe"
        ps.parent.mkdir(parents=True, exist_ok=True)
        ps.write_bytes(b"")

        # Build a key list large enough to exceed Windows' 32,767-character CreateProcess limit.
        large_keys = tuple(
            rf"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
            rf"\AppModel\PackageRepository\Extensions\windows.fileTypeAssociation\.yardnote\AppX{i:04d}abcdef1234567890"
            for i in range(300)
        )
        large_progids = tuple(f"AppX{i:04d}abcdef1234567890" for i in range(300))
        self.assertGreater(len(json.dumps(list(large_keys))), 32767)
        self.assertGreater(
            len(base64.b64encode(checks.INSPECT_REGISTRATIONS_SCRIPT.strip().encode("utf-16-le"))),
            32767,
        )

        clean_payload = {
            "packages": [],
            "manifest_protocols": [],
            "manifest_file_types": [],
            "protocol_contract_exists": False,
            "protocol_contract_keys": [],
            "file_contract_exists": False,
            "file_contract_keys": [],
            "repo_package_key_exists": False,
            "repo_package_keys": [],
            "scheme": {
                "key_exists": False,
                "registered_to_package": False,
                "existing_keys": [],
                "matched_keys": [],
                "matched_progids": [],
            },
            "extensions": {
                ".yardnote": {
                    "key_exists": False,
                    "registered_to_package": False,
                    "existing_keys": [],
                    "matched_keys": [],
                    "matched_progids": [],
                },
                ".ynote": {
                    "key_exists": False,
                    "registered_to_package": False,
                    "existing_keys": [],
                    "matched_keys": [],
                    "matched_progids": [],
                },
            },
            "appx_progids_for_package": [],
            "appx_progid_keys": [],
            "reprobed_keys": [
                {"key": key, "exists": False, "matches": False, "matched_progids": []}
                for key in large_keys
            ],
        }
        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = list(cmd)
            captured["cmdline"] = subprocess.list2cmdline(cmd)
            captured["env"] = dict(kwargs["env"])
            script_path = Path(cmd[cmd.index("-File") + 1])
            input_path = Path(captured["env"]["MSIX_TEST_INPUT_JSON"])
            captured["script_path"] = script_path
            captured["input_path"] = input_path
            captured["script_text"] = script_path.read_text(encoding="utf-8-sig")
            captured["input_raw"] = input_path.read_text(encoding="utf-8")
            captured["input_json"] = json.loads(captured["input_raw"])
            return SimpleNamespace(returncode=0, stdout=json.dumps(clean_payload), stderr="")

        with (
            patch.dict(os.environ, {"SystemRoot": str(win_root)}, clear=False),
            patch.object(checks.subprocess, "run", side_effect=fake_run),
        ):
            reg, outcome = checks.wait_for_uninstalled_registrations(
                checks.TEST_IDENTITY,
                package_full_name=f"{checks.TEST_IDENTITY}_1.2.3.0_x64__abc",
                package_family_name=f"{checks.TEST_IDENTITY}_abc",
                expected_keys=large_keys,
                expected_progids=large_progids,
            )

        self.assertIsInstance(outcome, str)
        self.assertIn(f"re-probed {len(large_keys)} install-observed key(s), all clean", outcome)
        self.assertEqual(len(reg["reprobed_keys"]), len(large_keys))
        self.assertEqual(captured["cmd"][0], str(ps))
        self.assertNotIn("-EncodedCommand", captured["cmd"])
        self.assertIn("-File", captured["cmd"])
        self.assertLess(len(captured["cmdline"]), 1000)
        self.assertNotIn("MSIX_TEST_EXPECTED_KEYS", captured["env"])
        self.assertNotIn("MSIX_TEST_EXPECTED_PROGIDS", captured["env"])
        for env_key, env_val in captured["env"].items():
            if env_key.startswith("MSIX_TEST_"):
                self.assertLess(len(env_val), 1000)
        self.assertIn("MSIX_TEST_INPUT_JSON", captured["script_text"])
        self.assertNotIn("MSIX_TEST_EXPECTED_KEYS", captured["script_text"])
        self.assertGreater(len(captured["input_raw"]), 32767)
        self.assertEqual(captured["input_json"]["expected_keys"], list(large_keys))
        self.assertEqual(captured["input_json"]["expected_progids"], list(large_progids))
        self.assertFalse(captured["script_path"].exists())
        self.assertFalse(captured["input_path"].exists())

    def test_verify_uninstalled_state_strictly_checks_standard_and_reprobed_install_keys(self):
        full_name = f"{checks.TEST_IDENTITY}_1.2.3.0_x64__abc"
        family_name = f"{checks.TEST_IDENTITY}_abc"
        progid = "AppXproto123"
        progid_key = rf"HKCU\Software\Classes\{progid}"
        pkg_repo_key = (
            r"HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel"
            rf"\PackageRepository\Extensions\windows.protocol\yard\{progid}"
        )
        shared_scheme_key = r"HKCU\Software\Classes\yard"
        shared_file_exts_key = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.yardnote"

        uninstalled = {
            "packages": [],
            "protocol_contract_exists": False,
            "protocol_contract_keys": [],
            "file_contract_exists": False,
            "file_contract_keys": [],
            "repo_package_key_exists": False,
            "repo_package_keys": [],
            "scheme": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
            "extensions": {
                ".yardnote": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
                ".ynote": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
            },
            "appx_progids_for_package": [],
            "appx_progid_keys": [],
            "reprobed_keys": [
                {"key": progid_key, "exists": False, "matches": False, "matched_progids": []},
                {"key": pkg_repo_key, "exists": False, "matches": False, "matched_progids": []},
                # Empty Explorer container key with zero references to the removed package is allowed.
                {"key": shared_file_exts_key, "exists": True, "matches": False, "matched_progids": []},
            ],
        }
        summary = checks.verify_uninstalled_state(
            uninstalled,
            package_full_name=full_name,
            package_family_name=family_name,
            expected_progids=(progid,),
        )
        self.assertIn("re-probed 3 install-observed key(s), all clean", summary)

        for label, bad in (
            ("still-installed", {**uninstalled, "packages": [full_name]}),
            ("protocol-contract", {**uninstalled, "protocol_contract_exists": True}),
            ("file-contract", {**uninstalled, "file_contract_exists": True}),
            ("repo-key", {**uninstalled, "repo_package_key_exists": True}),
            (
                "scheme-registered",
                {
                    **uninstalled,
                    "scheme": {
                        "key_exists": True,
                        "registered_to_package": True,
                        "matched_keys": [shared_scheme_key],
                        "matched_progids": [progid],
                    },
                },
            ),
            (
                "ext-registered",
                {
                    **uninstalled,
                    "extensions": {
                        **uninstalled["extensions"],
                        ".yardnote": {
                            "key_exists": True,
                            "registered_to_package": True,
                            "matched_keys": [r"HKCR\.yardnote"],
                            "matched_progids": ["AppX2"],
                        },
                    },
                },
            ),
            ("stale-progid", {**uninstalled, "appx_progids_for_package": ["AppX999"]}),
            (
                "reprobed-progid-key-still-exists",
                {
                    **uninstalled,
                    "reprobed_keys": [
                        {"key": progid_key, "exists": True, "matches": False, "matched_progids": []},
                    ],
                },
            ),
            (
                "reprobed-package-repo-leaf-still-exists",
                {
                    **uninstalled,
                    "reprobed_keys": [
                        {"key": pkg_repo_key, "exists": True, "matches": False, "matched_progids": []},
                    ],
                },
            ),
            (
                "reprobed-shared-key-still-matches",
                {
                    **uninstalled,
                    "reprobed_keys": [
                        {"key": shared_scheme_key, "exists": True, "matches": True, "matched_progids": []},
                    ],
                },
            ),
            (
                "reprobed-dangling-progid-ref",
                {
                    **uninstalled,
                    "reprobed_keys": [
                        {"key": shared_scheme_key, "exists": True, "matches": False, "matched_progids": [progid]},
                    ],
                },
            ),
        ):
            with self.subTest(label=label):
                with self.assertRaises(AssertionError):
                    checks.verify_uninstalled_state(
                        bad,
                        package_full_name=full_name,
                        package_family_name=family_name,
                        expected_progids=(progid,),
                    )

    def test_wait_for_uninstalled_registrations_retries_then_fails_strictly(self):
        progid_key = r"HKCU\Software\Classes\AppXstale1"
        dirty = {
            "packages": [],
            "appx_progids_for_package": ["AppXstale1"],
            "appx_progid_keys": [progid_key],
        }
        clean = {
            "packages": [],
            "appx_progids_for_package": [],
            "appx_progid_keys": [],
            "reprobed_keys": [{"key": progid_key, "exists": False, "matches": False, "matched_progids": []}],
        }

        # Cleans up on attempt 2.
        now = [0.0]
        calls = [0]

        def probe_cleans_up(*a, **kw):
            calls[0] += 1
            return dirty if calls[0] == 1 else clean

        _, outcome_ok = checks.wait_for_uninstalled_registrations(
            expected_keys=(progid_key,),
            expected_progids=("AppXstale1",),
            timeout=2.0,
            poll_interval=0.5,
            probe_fn=probe_cleans_up,
            sleep_fn=lambda dt: now.__setitem__(0, now[0] + dt),
            clock_fn=lambda: now[0],
        )
        self.assertIsInstance(outcome_ok, str)
        self.assertEqual(calls[0], 2)

        # Still dirty past timeout -> returns AssertionError strictly.
        now2 = [0.0]
        _, outcome_fail = checks.wait_for_uninstalled_registrations(
            expected_keys=(progid_key,),
            expected_progids=("AppXstale1",),
            timeout=1.0,
            poll_interval=0.5,
            probe_fn=lambda *a, **kw: dirty,
            sleep_fn=lambda dt: now2.__setitem__(0, now2[0] + dt),
            clock_fn=lambda: now2[0],
        )
        self.assertIsInstance(outcome_fail, AssertionError)
        self.assertIn("AppXstale1", str(outcome_fail))

    def test_run_install_run_does_not_fail_or_block_later_cases_on_missing_registry_observation(self):
        results = self.root / "results-no-reg-heuristic"
        install_dir = self.root / "WindowsApps/Pkg"
        (install_dir / "Assets").mkdir(parents=True)
        (install_dir / "Assets/icon-50.png").write_bytes(make_valid_png(50))
        (install_dir / "Assets/icon-150.png").write_bytes(make_valid_png(150))
        (install_dir / "Assets/icon-44.png").write_bytes(make_valid_png(44))
        (install_dir / "AppxManifest.xml").write_text(
            f"""<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="{checks.NS_FOUNDATION}" xmlns:uap="{checks.NS_UAP}" xmlns:uap3="{checks.NS_UAP3}" xmlns:uap10="{checks.NS_UAP10}" xmlns:rescap="{checks.NS_RESCAP}">
  <Identity Name="{checks.TEST_IDENTITY}" Publisher="{checks.TEST_PUBLISHER}" Version="{checks.TEST_VERSION}" ProcessorArchitecture="x64"/>
  <Properties><DisplayName>yard</DisplayName><PublisherDisplayName>{checks.TEST_PUBLISHER_DISPLAY}</PublisherDisplayName><Logo>Assets\\icon-50.png</Logo></Properties>
  <Resources><Resource Language="en-us"/></Resources>
  <Dependencies><TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.19041.0" MaxVersionTested="10.0.19041.0"/></Dependencies>
  <Applications>
    <Application Id="App" Executable="yard.exe" EntryPoint="Windows.FullTrustApplication" uap10:RuntimeBehavior="packagedClassicApp" uap10:TrustLevel="mediumIL">
      <uap:VisualElements DisplayName="yard" Description="yard" BackgroundColor="transparent" Square150x150Logo="Assets\\icon-150.png" Square44x44Logo="Assets\\icon-44.png"/>
      <Extensions>
        <uap:Extension Category="windows.protocol"><uap3:Protocol Name="yard" Parameters="&quot;%1&quot;"/></uap:Extension>
        <uap:Extension Category="windows.fileTypeAssociation"><uap3:FileTypeAssociation Name="file0" Parameters="&quot;%1&quot;"><uap:DisplayName>Yard Preview Note</uap:DisplayName><uap:SupportedFileTypes><uap:FileType>.yardnote</uap:FileType><uap:FileType>.ynote</uap:FileType></uap:SupportedFileTypes></uap3:FileTypeAssociation></uap:Extension>
      </Extensions>
    </Application>
  </Applications>
  <Capabilities><rescap:Capability Name="runFullTrust"/></Capabilities>
</Package>""",
            encoding="utf-8",
        )
        signed_msix = self.root / "signed.msix"
        cer_path = self.root / "cert.cer"
        signed_msix.write_bytes(b"msix")
        cer_path.write_bytes(b"cer")
        thumb = "AABBCCDDEEFF00112233445566778899AABBCCDD"
        pfn = f"{checks.TEST_IDENTITY}_abc123"
        full_name = f"{checks.TEST_IDENTITY}_{checks.TEST_VERSION}_x64__abc123"
        local_cache = self.root / "LocalAppData" / "Packages" / pfn / "LocalCache"
        logs_dir = local_cache / "Local" / "yard" / "logs"
        logs_dir.mkdir(parents=True)
        (local_cache / "Roaming" / "yard").mkdir(parents=True)
        (local_cache / "Roaming" / "yard" / "settings.schema.json").write_text("{}\n", encoding="utf-8")

        def fake_launch(_pfn):
            (logs_dir / "lifecycle.jsonl").write_text(
                jsonl(self.make_packaged_startup_records()), encoding="utf-8"
            )
            (logs_dir / "yard.log").write_text(
                "2026-12-14T00:00:00Z INFO  [yard_log::diagnostic_log] yard 0.1.0 starting\n",
                encoding="utf-8",
            )

        manifest_only_reg = {
            "packages": [full_name],
            "manifest_protocols": ["yard"],
            "manifest_file_types": [".yardnote", ".ynote"],
            "scheme": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
            "extensions": {
                ".yardnote": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
                ".ynote": {"key_exists": False, "registered_to_package": False, "matched_keys": [], "matched_progids": []},
            },
        }
        fake_feed = SimpleNamespace(port=12345, url="https://127.0.0.1:12345/feed/latest.json", snapshot=lambda: [])
        env_state = {"env_modified": False, "saved_lifecycle": None, "saved_home": None}

        with (
            patch.object(checks, "trust_public_cert"),
            patch.object(checks, "remove_appx_packages"),
            patch.object(checks, "add_appx_package"),
            patch.object(
                checks,
                "get_appx_packages",
                return_value=[{
                    "Name": checks.TEST_IDENTITY,
                    "Version": checks.TEST_VERSION,
                    "Architecture": "X64",
                    "Publisher": checks.TEST_PUBLISHER,
                    "PackageFullName": full_name,
                    "PackageFamilyName": pfn,
                    "InstallLocation": str(install_dir),
                    "Status": "Ok",
                }],
            ),
            patch.object(
                checks,
                "wait_for_installed_registrations",
                return_value=(
                    manifest_only_reg,
                    checks.summarize_installed_registrations(manifest_only_reg),
                ),
            ),
            patch.object(checks, "get_user_env", return_value=None),
            patch.object(checks, "set_user_env"),
            patch.object(checks, "package_local_cache_dir", return_value=local_cache),
            patch.object(checks, "launch_packaged_app", side_effect=fake_launch),
            patch.object(
                checks,
                "wait_for_packaged_window",
                return_value={
                    "pid": 4242, "class_name": "Zed::Window", "title": "yard",
                    "uia_name": "yard", "uia_width": 800, "uia_height": 600,
                },
            ),
            patch.object(checks, "close_packaged_processes", return_value=[{"pid": 4242, "forced": False, "exited": True}]),
            patch.object(checks, "wait_for_no_packaged_processes"),
            patch.object(checks, "UPDATE_CHECK_OBSERVE_SECONDS", 0.0),
            patch.object(checks.time, "sleep"),
        ):
            installed = checks.run_install_run_case(
                results,
                sideload_artifact={"signed_msix": signed_msix, "cer_path": cer_path, "thumbprint": thumb},
                feed_server=fake_feed,
                env_state=env_state,
            )

        self.assertIsNotNone(installed)
        self.assertEqual(installed["install_run_status"], "PASS")
        result_txt = (results / "msix-install-run/result.txt").read_text(encoding="utf-8")
        self.assertTrue(result_txt.startswith("PASS\n"))
        self.assertTrue((results / "msix-install-run/registrations-after-install.json").is_file())
        checks_txt = (results / "msix-install-run/checks.txt").read_text(encoding="utf-8")
        self.assertIn("msix-open-url-and-file", checks_txt)

    def test_post_install_failure_does_not_hide_later_cases_while_install_failure_does(self):
        signed_msix = self.root / "signed2.msix"
        cer_path = self.root / "cert2.cer"
        signed_msix.write_bytes(b"msix")
        cer_path.write_bytes(b"cer")
        thumb = "11223344556677889900AABBCCDDEEFF00112233"
        fake_feed = SimpleNamespace(port=12345, url="https://127.0.0.1:12345/feed/latest.json", snapshot=lambda: [])

        # Case A: Add-AppxPackage fails -> returns None -> later cases say install did not install one.
        res_a = self.root / "results-install-fail"
        env_a = {"env_modified": False, "saved_lifecycle": None, "saved_home": None}
        with (
            patch.object(checks, "trust_public_cert"),
            patch.object(checks, "remove_appx_packages"),
            patch.object(checks, "add_appx_package", side_effect=RuntimeError("Add-AppxPackage failed")),
        ):
            installed_a = checks.run_install_run_case(
                res_a,
                sideload_artifact={"signed_msix": signed_msix, "cer_path": cer_path, "thumbprint": thumb},
                feed_server=fake_feed,
                env_state=env_a,
            )
        self.assertIsNone(installed_a)
        checks.run_open_url_and_file_case(
            res_a,
            shared_tmp=self.root,
            installed_info=installed_a,
            feed_server=fake_feed,
            thumbprint=thumb,
            env_state=env_a,
        )
        checks.run_uninstall_case(res_a, installed_info=installed_a, thumbprint=thumb, env_state=env_a)
        self.assertIn("did not install one", (res_a / "msix-open-url-and-file/result.txt").read_text(encoding="utf-8"))
        self.assertIn("did not install one", (res_a / "msix-uninstall/result.txt").read_text(encoding="utf-8"))

        # Case B: Install succeeds, registry observes exact keys, then launch fails ->
        # msix-install-run is FAIL, but installed_info with observed keys is still returned so
        # msix-uninstall still runs and re-probes those exact keys.
        res_b = self.root / "results-post-install-fail"
        install_dir = self.root / "WindowsApps/PkgB"
        install_dir.mkdir(parents=True)
        full_name = f"{checks.TEST_IDENTITY}_{checks.TEST_VERSION}_x64__xyz789"
        pfn = f"{checks.TEST_IDENTITY}_xyz789"
        observed_key = r"HKCU\Software\Classes\AppXobs999"
        obs_reg = {
            "packages": [full_name],
            "manifest_protocols": ["yard"],
            "manifest_file_types": [".yardnote", ".ynote"],
            "scheme": {"key_exists": True, "registered_to_package": True, "matched_keys": [observed_key], "matched_progids": ["AppXobs999"]},
            "extensions": {
                ".yardnote": {"key_exists": True, "registered_to_package": True, "matched_keys": [observed_key], "matched_progids": ["AppXobs999"]},
                ".ynote": {"key_exists": True, "registered_to_package": True, "matched_keys": [observed_key], "matched_progids": ["AppXobs999"]},
            },
            "appx_progids_for_package": ["AppXobs999"],
            "appx_progid_keys": [observed_key],
        }
        env_b = {"env_modified": False, "saved_lifecycle": None, "saved_home": None}
        with (
            patch.object(checks, "trust_public_cert"),
            patch.object(checks, "remove_appx_packages"),
            patch.object(checks, "add_appx_package"),
            patch.object(
                checks,
                "get_appx_packages",
                return_value=[{
                    "Name": checks.TEST_IDENTITY,
                    "Version": checks.TEST_VERSION,
                    "Architecture": "X64",
                    "Publisher": checks.TEST_PUBLISHER,
                    "PackageFullName": full_name,
                    "PackageFamilyName": pfn,
                    "InstallLocation": str(install_dir),
                    "Status": "Ok",
                }],
            ),
            patch.object(checks, "verify_manifest", return_value="<Package/>"),
            patch.object(
                checks,
                "wait_for_installed_registrations",
                return_value=(obs_reg, checks.summarize_installed_registrations(obs_reg)),
            ),
            patch.object(checks, "get_user_env", return_value=None),
            patch.object(checks, "set_user_env"),
            patch.object(checks, "package_local_cache_dir", return_value=self.root / "cache-b"),
            patch.object(checks, "launch_packaged_app", side_effect=RuntimeError("launch failed")),
            patch.object(checks, "close_packaged_processes"),
            patch.object(checks.time, "sleep"),
        ):
            installed_b = checks.run_install_run_case(
                res_b,
                sideload_artifact={"signed_msix": signed_msix, "cer_path": cer_path, "thumbprint": thumb},
                feed_server=fake_feed,
                env_state=env_b,
            )

        self.assertIsNotNone(installed_b)
        self.assertEqual(installed_b["install_run_status"], "FAIL")
        self.assertEqual(installed_b["observed_registration_keys"], [observed_key])
        self.assertEqual(installed_b["observed_progids"], ["AppXobs999"])
        self.assertTrue((res_b / "msix-install-run/result.txt").read_text(encoding="utf-8").startswith("FAIL\n"))

        reprobed_calls = []

        def fake_uninstall_probe(*args, **kwargs):
            reprobed_calls.append(kwargs)
            return {
                "packages": [],
                "reprobed_keys": [{"key": observed_key, "exists": False, "matches": False, "matched_progids": []}],
            }

        with (
            patch.object(checks, "close_packaged_processes"),
            patch.object(checks, "wait_for_no_packaged_processes"),
            patch.object(checks, "remove_appx_packages"),
            patch.object(checks, "inspect_registrations", side_effect=fake_uninstall_probe),
            patch.object(checks, "remove_cert_from_all_stores"),
            patch.object(checks, "set_user_env"),
        ):
            checks.run_uninstall_case(res_b, installed_info=installed_b, thumbprint=thumb, env_state=env_b)

        self.assertTrue((res_b / "msix-uninstall/result.txt").read_text(encoding="utf-8").startswith("PASS\n"))
        self.assertTrue((res_b / "msix-uninstall/registrations-after-uninstall.json").is_file())
        self.assertEqual(reprobed_calls[0]["expected_keys"], (observed_key,))
        self.assertEqual(reprobed_calls[0]["expected_progids"], ("AppXobs999",))

    def test_find_real_packaged_window_filters_process_bounds_and_visibility(self):
        probe = {
            "processes": [
                {"pid": 100, "in_install_dir": True},
                {"pid": 200, "in_install_dir": True},
            ],
            "windows": [
                {
                    "handle": 1, "pid": 100, "class_name": "Zed::Window", "title": "yard",
                    "uia_name": "yard", "uia_width": 0, "uia_height": 0, "uia_offscreen": False,
                },
                {
                    "handle": 2, "pid": 100, "class_name": "Zed::Window", "title": "yard",
                    "uia_name": "yard", "uia_width": 800, "uia_height": 600, "uia_offscreen": True,
                },
                {
                    "handle": 3, "pid": 200, "class_name": "Zed::Window", "title": "yard",
                    "uia_name": "yard", "uia_width": 1024, "uia_height": 768, "uia_offscreen": False,
                },
            ],
        }
        win = checks.find_real_packaged_window(probe)
        self.assertIsNotNone(win)
        self.assertEqual(win["pid"], 200)
        self.assertIsNone(checks.find_real_packaged_window(probe, exclude_pids=(200,)))

    def test_main_always_uninstalls_restores_env_and_removes_cert_on_failure(self):
        source = self.make_fake_source()
        results = self.root / "results-main-finally"
        thumb = "AABBCCDDEEFF00112233445566778899AABBCCDD"
        installed = {
            "name": checks.TEST_IDENTITY,
            "version": checks.TEST_VERSION,
            "architecture": "X64",
            "package_full_name": f"{checks.TEST_IDENTITY}_1.2.3.0_x64__abc",
            "package_family_name": f"{checks.TEST_IDENTITY}_abc",
            "install_location": str(self.root / "fake-install"),
        }
        events = []

        def fake_install_run(res, *, sideload_artifact, feed_server, env_state):
            env_state["saved_lifecycle"] = "prev"
            env_state["saved_home"] = None
            env_state["env_modified"] = True
            return installed

        def fake_open_boom(*args, **kwargs):
            raise RuntimeError("simulated mid-run crash")

        with (
            patch.object(checks, "host_system", return_value="windows"),
            patch.object(checks, "build_xtask", return_value=(0, "")),
            patch.object(checks, "run_preview_case"),
            patch.object(checks, "run_refused_case"),
            patch.object(
                checks,
                "run_pack_sideload_case",
                return_value={
                    "signed_msix": self.root / "signed.msix",
                    "cer_path": self.root / "cert.cer",
                    "thumbprint": thumb,
                    "executable": "yard.exe",
                },
            ),
            patch.object(checks, "run_pack_store_case"),
            patch.object(checks, "run_altered_refused_case"),
            patch.object(checks, "run_install_run_case", side_effect=fake_install_run),
            patch.object(checks, "run_open_url_and_file_case", side_effect=fake_open_boom),
            patch.object(checks, "close_packaged_processes", side_effect=lambda loc: events.append(("close", loc))),
            patch.object(checks, "set_user_env", side_effect=lambda k, v: events.append(("env", k, v))),
            patch.object(checks, "remove_appx_packages", side_effect=lambda ident: events.append(("remove_pkg", ident))),
            patch.object(checks, "remove_cert_from_all_stores", side_effect=lambda t: events.append(("remove_cert", t))),
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated mid-run crash"):
                checks.main(source, results)

        self.assertIn(("close", installed["install_location"]), events)
        self.assertIn(("env", "YARD_LIFECYCLE", "prev"), events)
        self.assertIn(("env", "YARD_HOME", None), events)
        self.assertIn(("remove_pkg", checks.TEST_IDENTITY), events)
        self.assertIn(("remove_cert", thumb), events)


if __name__ == "__main__":
    unittest.main()
