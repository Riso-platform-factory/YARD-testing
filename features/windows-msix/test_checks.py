"""Unit tests for features/windows-msix/checks.py and report.py."""

import importlib.util
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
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
        for os_name in ("linux", "windows"):
            fake = SimpleNamespace(
                read_case=lambda name, os_n: {
                    "case": name,
                    "status": "PASS" if name == "msix-manifest-preview" else "FAIL",
                    "detail": "Original failure detail",
                    "evidence": [],
                }
            )
            rows = report_mod.rows(fake, feature, os_name)
            self.assertEqual(len(rows), 2)
            self.assertIn("AppxManifest.xml", rows[0]["detail"])
            self.assertEqual("MakeAppx.exe" in rows[0]["detail"], os_name == "windows")
            self.assertEqual(rows[1]["detail"], "Original failure detail")

    def test_feature_registration_and_no_issues(self):
        plan = features_mod.selected_features("windows-msix")
        self.assertEqual(len(plan), 1)
        feature = plan[0]
        self.assertIsNone(feature["tour"])
        self.assertEqual(feature["no_app_cases"], ["msix-manifest-preview", "msix-refused"])
        self.assertEqual(features_mod.issue_matrix(plan), [])
        listed = (REPO / "features.txt").read_text(encoding="utf-8").strip().split(",")
        self.assertIn("windows-msix", listed)
        workflow = (REPO / ".github/workflows/runner-tests.yml").read_text(encoding="utf-8")
        self.assertIn(",windows-msix", workflow)


if __name__ == "__main__":
    unittest.main()
