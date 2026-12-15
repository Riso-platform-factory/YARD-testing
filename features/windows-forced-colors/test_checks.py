"""Unit tests for features/windows-forced-colors checks, manifest, and report."""

import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

REPO = Path(__file__).resolve().parents[2]
FEATURE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "scripts"))


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


checks = load_module("wfc_checks", FEATURE_DIR / "checks.py")
report_mod = load_module("wfc_report", FEATURE_DIR / "report.py")
features_mod = load_module("wfc_features", REPO / "scripts/features.py")


def encode_png_rgb(width, height, pixels):
    """Build a minimal valid 8-bit RGB PNG from a width*height*3 bytearray."""
    def chunk(kind, payload):
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # Filter type 0 (None)
        raw.extend(pixels[y * stride:(y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw)))
        + chunk(b"IEND", b"")
    )


def rgb_tuple(rgb_int):
    return ((rgb_int >> 16) & 0xFF, (rgb_int >> 8) & 0xFF, rgb_int & 0xFF)


def palette_dict(roles_ints):
    return {role: list(rgb_tuple(val)) for role, val in zip(checks.ROLES, roles_ints)}


def draw_rect(pixels, width, height, x, y, w, h, rgb):
    r, g, b = rgb
    for py in range(max(0, y), min(height, y + h)):
        for px in range(max(0, x), min(width, x + w)):
            off = (py * width + px) * 3
            pixels[off] = r
            pixels[off + 1] = g
            pixels[off + 2] = b


def render_swatch_card(roles_ints, *, scale=1.0, rows_layout=(6, 2), swap=None, drop_last=False,
                       corrupt_index=None, bg_override=None):
    w = int(round(max(620, 40 + max(rows_layout) * 86) * scale))
    h = int(round(260 * scale))
    pal = [rgb_tuple(v) for v in roles_ints]
    if swap is not None:
        i, j = swap
        pal[i], pal[j] = pal[j], pal[i]
    window_rgb = bg_override if bg_override is not None else pal[0]
    border_rgb = pal[1]
    pixels = bytearray(w * h * 3)
    draw_rect(pixels, w, h, 0, 0, w, h, window_rgb)

    sw = int(round(32 * scale))
    sh = int(round(24 * scale))
    bw = max(1, int(round(1 * scale)))
    idx = 0
    y = int(round(40 * scale))
    for count in rows_layout:
        x = int(round(20 * scale))
        for _ in range(count):
            if drop_last and idx == 7:
                break
            fill = pal[idx]
            draw_rect(pixels, w, h, x, y, sw, sh, border_rgb)
            draw_rect(pixels, w, h, x + bw, y + bw, sw - 2 * bw, sh - 2 * bw, fill)
            if corrupt_index == idx:
                # Paint alternating stripes so interior fails uniformity check.
                for py in range(y + bw, y + sh - bw, 2):
                    draw_rect(pixels, w, h, x + bw, py, sw - 2 * bw, 1, (255, 0, 255))
            # Draw small irregular label noise below the swatch (should never be mistaken for a swatch).
            draw_rect(pixels, w, h, x, y + sh + int(round(5 * scale)), int(round(45 * scale)), int(round(8 * scale)), border_rgb)
            x += int(round(86 * scale))
            idx += 1
        y += int(round(56 * scale))
    return encode_png_rgb(w, h, pixels)


def write_trace(home, records, yard_log="", stdout="", stderr=""):
    logs = home / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "lifecycle.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records), encoding="utf-8"
    )
    (logs / "yard.log").write_text(
        "2026-12-15T00:00:00Z INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n"
        + yard_log,
        encoding="utf-8",
    )
    if stdout:
        (home.parent / "stdout.log").write_text(stdout, encoding="utf-8")
    if stderr:
        (home.parent / "stderr.log").write_text(stderr, encoding="utf-8")


def base_fixed_records(tour_case, forced=True, theme="One Dark", high_contrast=True):
    """Build a trace matching YARD's real startup shape: tour-init installs the fixed source,
    then a11y-preferences starts afterwards under app-startup with trigger=startup."""
    return [
        dict(kind="run-start", t=10, name="yard", version="0.1.0", identifier="vn.risotech.yard", os="windows"),
        dict(kind="group-start", t=20, id=1, parent=None, name="app-startup", fields={}, thread="main"),
        dict(kind="group-start", t=25, id=2, parent=1, name="color-snapshot",
             fields={"theme": "One Dark", "forced_colors": False}, thread="main"),
        dict(kind="group-end", t=26, id=2, outcome="success"),
        dict(kind="group-start", t=30, id=5, parent=1, name="windows-forced-colors-tour-init",
             fields={"case": tour_case}, thread="main"),
        dict(kind="line", t=31, group=5, level="DEBUG", target="windows_forced_colors_tour",
             message="placed tour card", fields={}),
        dict(kind="group-end", t=32, id=5, outcome="success"),
        dict(kind="group-start", t=40, id=6, parent=1, name="a11y-preferences", fields={"source": "test"}, thread="main"),
        dict(kind="line", t=42, group=6, level="DEBUG", target="yard_ui::a11y_preferences", message="",
             fields={"trigger": "startup", "available": forced, "changed": forced}),
        dict(kind="group-start", t=43, id=7, parent=6, name="a11y-apply",
             fields={"forced_colors": forced, "high_contrast": high_contrast, "reduce_motion": False, "text_scale": 1.0}, thread="main"),
        dict(kind="group-start", t=44, id=8, parent=7, name="theme-apply",
             fields={"mode": "dark", "theme": theme}, thread="main"),
        dict(kind="group-start", t=45, id=9, parent=8, name="color-snapshot",
             fields={"theme": theme, "forced_colors": forced}, thread="main"),
        dict(kind="group-end", t=46, id=9, outcome="success"),
        dict(kind="group-end", t=47, id=8, outcome="success"),
        dict(kind="group-end", t=48, id=7, outcome="success"),
        dict(kind="group-end", t=49, id=6, outcome="success"),
        dict(kind="group-end", t=59, id=1, outcome="success"),
        dict(kind="run-end", t=60),
    ]


class WindowsForcedColorsChecksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = patch.dict(os.environ, RESULTS=str(self.root))
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_manifest_and_features_txt_integration(self):
        plan = features_mod.selected_features()
        slugs = [f["slug"] for f in plan]
        self.assertIn("windows-forced-colors", slugs)
        feature = next(f for f in plan if f["slug"] == "windows-forced-colors")
        self.assertEqual(feature["tour"], "WINDOWS_FORCED_COLORS_TOUR")
        self.assertEqual(len(feature["commit"]), 40)
        self.assertIn("forced-colors-aquatic", feature["cases"]["linux"])
        self.assertIn("forced-colors-transition", feature["cases"]["linux"])
        self.assertNotIn("forced-colors-live", feature["cases"]["linux"])
        self.assertIn("forced-colors-live", feature["cases"]["windows"])
        self.assertEqual(features_mod.issue_matrix([feature]), [{'os': 'windows', 'issue': 106}])

    def test_parse_theme_file_encodings_and_colors(self):
        content = (
            "; Windows built-in contrast theme\n"
            "[Theme]\n"
            "DisplayName=@%SystemRoot%\\System32\\themeui.dll,-2060\n\n"
            "[Control Panel\\Colors]\n"
            "Window=32 32 32\n"
            "WindowText=255 255 255\n"
            "ButtonFace=32 32 32\n"
            "ButtonText=255 255 255\n"
            "Hilight=142 227 240\n"
            "HilightText=38 59 80\n"
            "GrayText=166 166 166\n"
            "HotTrackingColor=117 233 252\n"
        )
        for name, enc in (("utf8.theme", "utf-8"), ("utf16.theme", "utf-16"), ("cp1252.theme", "cp1252")):
            with self.subTest(encoding=enc):
                p = self.root / name
                p.write_bytes(content.encode(enc))
                parsed = checks.parse_theme_file(p)
                self.assertEqual(parsed, palette_dict(checks.FIXED_PALETTES["aquatic"]))

    def test_check_swatches_matches_all_palettes_and_dpi_scales(self):
        for slug, roles_ints in checks.FIXED_PALETTES.items():
            for scale, layout in ((1.0, (6, 2)), (1.5, (4, 4)), (1.0, (8,))):
                with self.subTest(slug=slug, scale=scale, layout=layout):
                    png = self.root / f"{slug}-{scale}-{len(layout)}.png"
                    pal = self.root / f"{slug}.json"
                    png.write_bytes(render_swatch_card(roles_ints, scale=scale, rows_layout=layout))
                    pal.write_text(json.dumps(palette_dict(roles_ints)), encoding="utf-8")
                    msg = checks.check_swatches(png, pal, scale=scale)
                    self.assertIn("verified 8 swatches", msg)

    def test_check_swatches_rejects_swapped_missing_nonuniform_or_wrong_bg(self):
        roles = checks.FIXED_PALETTES["custom"]
        pal = self.root / "custom.json"
        pal.write_text(json.dumps(palette_dict(roles)), encoding="utf-8")

        for scenario, kwargs in (
            ("swapped-roles", dict(swap=(2, 4))),
            ("missing-swatch", dict(drop_last=True)),
            ("corrupt-interior", dict(corrupt_index=5)),
            ("wrong-background", dict(bg_override=(200, 10, 10))),
        ):
            with self.subTest(scenario=scenario):
                png = self.root / f"{scenario}.png"
                png.write_bytes(render_swatch_card(roles, **kwargs))
                with self.assertRaises(AssertionError):
                    checks.check_swatches(png, pal, scale=1.0)

    def test_check_region_colors_for_menu_and_focused_row(self):
        roles = checks.FIXED_PALETTES["desert"]
        pal_path = self.root / "desert.json"
        pal_path.write_text(json.dumps(palette_dict(roles)), encoding="utf-8")
        w, h = 200, 120
        pixels = bytearray(w * h * 3)
        draw_rect(pixels, w, h, 0, 0, w, h, rgb_tuple(roles[0]))  # Window
        draw_rect(pixels, w, h, 20, 20, 120, 60, rgb_tuple(roles[1]))  # WindowText border
        draw_rect(pixels, w, h, 22, 22, 116, 56, rgb_tuple(roles[0]))  # Window surface
        draw_rect(pixels, w, h, 24, 26, 112, 20, rgb_tuple(roles[4]))  # Highlight row
        png = self.root / "menu.png"
        png.write_bytes(encode_png_rgb(w, h, pixels))

        msg = checks.check_region_colors(png, pal_path, (20, 20, 120, 60), ["Window", "WindowText", "Highlight"])
        self.assertIn("Highlight=", msg)
        with self.assertRaises(AssertionError):
            checks.check_region_colors(png, pal_path, (20, 20, 120, 60), ["Hotlight"])

    def test_logs_fixed_cases_pass_and_reject_wrong_flag_or_warn(self):
        for slug in checks.FIXED_CASES:
            with self.subTest(slug=slug):
                home = self.root / f"forced-colors-{slug}" / "home"
                records = base_fixed_records(slug, forced=True)
                # Verify timestamp matching a color hex (202020) does not false-positive.
                records[1]["t"] = 1202020
                write_trace(home, records, stderr=f"  0.100s ▶ [app-startup > windows-forced-colors-tour-init{{case={slug}}}]\n")
                checks.check_logs(slug, home, os_name="windows")

        # Unrelated environment WARN outside scope is ignored; scoped WARN fails.
        home = self.root / "forced-colors-aquatic-warn" / "home"
        records = base_fixed_records("aquatic", forced=True)
        records.insert(-2, dict(kind="line", t=59, group=1, level="WARN", target="yard_shell::system_events",
                                message="network unavailable", fields={}))
        write_trace(home, records, yard_log="2026-12-15T00:00:01Z WARN  [yard_shell::system_events] network unavailable\n")
        checks.check_logs("aquatic", home, os_name="linux")

        records.insert(-2, dict(kind="line", t=59, group=6, level="WARN", target="yard_ui::a11y_preferences",
                                message="unexpected warning", fields={}))
        write_trace(home, records)
        with self.assertRaises(AssertionError):
            checks.check_logs("aquatic", home, os_name="linux")

        # Startup palette read occurring before tour-init fails.
        home = self.root / "forced-colors-aquatic-order" / "home"
        bad_order = [
            dict(kind="run-start", t=10, name="yard", version="0.1.0", identifier="vn.risotech.yard", os="linux"),
            dict(kind="group-start", t=20, id=1, parent=None, name="app-startup", fields={}, thread="main"),
            dict(kind="group-start", t=25, id=6, parent=1, name="a11y-preferences", fields={"source": "test"}, thread="main"),
            dict(kind="line", t=26, group=6, level="DEBUG", target="yard_ui::a11y_preferences", message="",
                 fields={"trigger": "startup", "available": True, "changed": True}),
            dict(kind="group-start", t=27, id=7, parent=6, name="a11y-apply",
                 fields={"forced_colors": True, "high_contrast": True, "reduce_motion": False, "text_scale": 1.0}, thread="main"),
            dict(kind="group-start", t=28, id=8, parent=7, name="color-snapshot",
                 fields={"theme": "One Dark", "forced_colors": True}, thread="main"),
            dict(kind="group-end", t=29, id=8, outcome="success"),
            dict(kind="group-end", t=30, id=7, outcome="success"),
            dict(kind="group-end", t=31, id=6, outcome="success"),
            dict(kind="group-start", t=40, id=5, parent=1, name="windows-forced-colors-tour-init",
                 fields={"case": "aquatic"}, thread="main"),
            dict(kind="group-end", t=41, id=5, outcome="success"),
            dict(kind="group-end", t=42, id=1, outcome="success"),
            dict(kind="run-end", t=43),
        ]
        write_trace(home, bad_order)
        with self.assertRaises(AssertionError):
            checks.check_logs("aquatic", home, os_name="linux")

        # Wrong forced_colors flag fails.
        home = self.root / "forced-colors-aquatic-flag" / "home"
        write_trace(home, base_fixed_records("aquatic", forced=False))
        with self.assertRaises(AssertionError):
            checks.check_logs("aquatic", home, os_name="linux")

    def test_logs_unavailable_requires_exact_single_handled_warn_and_fallback(self):
        home = self.root / "forced-colors-unavailable" / "home"
        records = base_fixed_records("unavailable", forced=False, theme="Dark High Contrast", high_contrast=True)
        warn_row = dict(kind="line", t=41, group=6, level="WARN", target="yard_ui::a11y_preferences",
                        message=checks.UNAVAILABLE_WARN, fields={})
        records.insert(8, warn_row)
        warn_diag = f"2026-12-15T00:00:01Z WARN  [yard_ui::a11y_preferences] {checks.UNAVAILABLE_WARN}\n"
        write_trace(home, records, yard_log=warn_diag)
        checks.check_logs("unavailable", home, os_name="linux")

        # Missing high_contrast=True fallback fails.
        bad_hc = base_fixed_records("unavailable", forced=False, theme="Dark High Contrast", high_contrast=False)
        bad_hc.insert(8, warn_row)
        write_trace(home, bad_hc, yard_log=warn_diag)
        with self.assertRaises(AssertionError):
            checks.check_logs("unavailable", home, os_name="linux")

        # Duplicate WARN in yard.log fails.
        write_trace(home, records, yard_log=warn_diag * 2)
        with self.assertRaises(AssertionError):
            checks.check_logs("unavailable", home, os_name="linux")

        # Missing WARN fails.
        write_trace(home, base_fixed_records("unavailable", forced=False, theme="Dark High Contrast"))
        with self.assertRaises(AssertionError):
            checks.check_logs("unavailable", home, os_name="linux")

    def test_logs_transition_enforces_exact_step_apply_and_duplicate_zero_counts(self):
        def make_transition(duplicate_applies=False):
            records = base_fixed_records("transition", forced=True)[:-1]  # strip run-end
            gid = 20
            for step, avail, changed, applies, fc in checks.TRANSITION_STEPS:
                step_id = gid
                pref_id = gid + 1
                records.append(dict(kind="group-start", t=100 + gid, id=step_id, parent=None,
                                    name=checks.STEP_GROUP, fields={"case": "transition", "step": step}, thread="main"))
                records.append(dict(kind="group-start", t=101 + gid, id=pref_id, parent=step_id,
                                    name="a11y-preferences", fields={"source": "test"}, thread="main"))
                records.append(dict(kind="line", t=102 + gid, group=pref_id, level="DEBUG",
                                    target="yard_ui::a11y_preferences", message="",
                                    fields={"trigger": "notification", "available": avail, "changed": changed}))
                if applies or (step == "duplicate" and duplicate_applies):
                    apply_id = gid + 2
                    snap_id = gid + 3
                    flag = True if fc is None else fc
                    records.append(dict(kind="group-start", t=103 + gid, id=apply_id, parent=pref_id,
                                        name="a11y-apply", fields={"forced_colors": flag, "high_contrast": flag}, thread="main"))
                    records.append(dict(kind="group-start", t=104 + gid, id=snap_id, parent=apply_id,
                                        name="color-snapshot", fields={"theme": "One Dark", "forced_colors": flag}, thread="main"))
                    records.append(dict(kind="group-end", t=105 + gid, id=snap_id, outcome="success"))
                    records.append(dict(kind="group-end", t=106 + gid, id=apply_id, outcome="success"))
                records.append(dict(kind="group-end", t=107 + gid, id=pref_id, outcome="success"))
                records.append(dict(kind="group-end", t=108 + gid, id=step_id, outcome="success"))
                gid += 10
            records.append(dict(kind="run-end", t=999))
            return records

        home = self.root / "forced-colors-transition" / "home"
        write_trace(home, make_transition(duplicate_applies=False))
        checks.check_logs("transition", home, os_name="linux")
        msg = checks.wait_step_end(home, "transition", "duplicate", after=0, timeout=1.0)
        self.assertIn("step=duplicate", msg)

        write_trace(home, make_transition(duplicate_applies=True))
        with self.assertRaises(AssertionError):
            checks.check_logs("transition", home, os_name="linux")

    def test_logs_live_checks_notifications_and_dynamic_color_privacy(self):
        records = [
            dict(kind="run-start", t=10, name="yard", version="0.1.0", identifier="vn.risotech.yard", os="windows"),
            dict(kind="group-start", t=20, id=1, parent=None, name="app-startup", fields={}, thread="main"),
            dict(kind="group-start", t=25, id=2, parent=1, name="a11y-preferences", fields={"source": "windows"}, thread="main"),
            dict(kind="line", t=26, group=2, level="DEBUG", target="yard_ui::a11y_preferences", message="",
                 fields={"trigger": "startup", "available": False, "changed": False}),
            dict(kind="group-start", t=27, id=3, parent=2, name="a11y-apply",
                 fields={"forced_colors": False, "high_contrast": False}, thread="main"),
            dict(kind="group-start", t=28, id=4, parent=3, name="color-snapshot",
                 fields={"theme": "One Dark", "forced_colors": False}, thread="main"),
            dict(kind="group-end", t=29, id=4, outcome="success"),
            dict(kind="group-end", t=30, id=3, outcome="success"),
            dict(kind="group-end", t=31, id=2, outcome="success"),
            dict(kind="group-start", t=35, id=5, parent=1, name="windows-forced-colors-tour-init",
                 fields={"case": "live"}, thread="main"),
            dict(kind="group-end", t=36, id=5, outcome="success"),
            dict(kind="group-end", t=37, id=1, outcome="success"),
        ]
        gid = 20
        for idx in range(5):
            on = idx < 4
            records.extend([
                dict(kind="group-start", t=100 + gid, id=gid, parent=None, name="a11y-preferences",
                     fields={"source": "windows"}, thread="main"),
                dict(kind="line", t=101 + gid, group=gid, level="DEBUG", target="yard_ui::a11y_preferences", message="",
                     fields={"trigger": "notification", "available": on, "changed": True}),
                dict(kind="group-start", t=102 + gid, id=gid + 1, parent=gid, name="a11y-apply",
                     fields={"forced_colors": on, "high_contrast": on}, thread="main"),
                dict(kind="group-start", t=103 + gid, id=gid + 2, parent=gid + 1, name="color-snapshot",
                     fields={"theme": "One Dark", "forced_colors": on}, thread="main"),
                dict(kind="group-end", t=104 + gid, id=gid + 2, outcome="success"),
                dict(kind="group-end", t=105 + gid, id=gid + 1, outcome="success"),
                dict(kind="group-end", t=106 + gid, id=gid, outcome="success"),
            ])
            gid += 10
        records.append(dict(kind="run-end", t=999))

        home = self.root / "forced-colors-live" / "home"
        extra_pal = self.root / "forced-colors-live" / "live-sentinel-syscolors.json"
        sentinel_roles = [0x1A2B3C, 0x4D5E6F, 0x7A8B9E, 0xA1B2C4, 0xD4E5F7, 0x2E1D0C, 0x5F4E3D, 0x8E7D6C]
        home.parent.mkdir(parents=True, exist_ok=True)
        extra_pal.write_text(json.dumps(palette_dict(sentinel_roles)), encoding="utf-8")

        # Test wait_live_step mid-run (after first contrast theme switch, before turning off).
        write_trace(home, records[:19])
        msg_on = checks.wait_live_step(home, after=12, available=True, forced_colors=True, timeout=1.0)
        self.assertIn("available=True", msg_on)

        # Full run including return to none.
        write_trace(home, records)
        msg_off = checks.wait_live_step(home, after=40, available=False, forced_colors=False, timeout=1.0)
        self.assertIn("available=False", msg_off)
        checks.check_logs("live", home, os_name="windows", extra_palette_paths=[str(extra_pal)])

        # Leaking a dynamic GetSysColor hex/decimal or theme path fails privacy.
        for leak_line in (
            "2026-12-15T00:00:01Z INFO  [yard_ui] saw 1a2b3c\n",
            "2026-12-15T00:00:01Z INFO  [yard_ui] saw hcblack.theme\n",
            "2026-12-15T00:00:01Z INFO  [yard_ui] Aquatic theme applied\n",
            "2026-12-15T00:00:01Z INFO  [yard_ui] HKCU\\Control Panel\\Colors\n",
            "2026-12-15T00:00:01Z INFO  [yard_ui] rgb(1, 2, 3)\n",
        ):
            with self.subTest(leak=leak_line.strip()):
                write_trace(home, records, yard_log=leak_line)
                with self.assertRaisesRegex(AssertionError, "log privacy violations"):
                    checks.check_logs("live", home, os_name="windows", extra_palette_paths=[str(extra_pal)])

    def test_report_attaches_live_syscolors_and_preserves_failure(self):
        live_dir = self.root / "forced-colors-live"
        live_dir.mkdir()
        (live_dir / "live-aquatic-syscolors.json").write_text("{}", encoding="utf-8")
        feature = {
            "cases": {
                "windows": ["forced-colors-aquatic", "forced-colors-live"],
                "linux": ["forced-colors-aquatic"],
            }
        }
        report = SimpleNamespace(
            ROOT=self.root,
            read_case=lambda name, os_name: dict(
                case=name,
                status="PASS" if name == "forced-colors-live" else "FAIL",
                detail="Base detail.",
                evidence=[],
            ),
        )
        rows = report_mod.rows(report, feature, "windows")
        self.assertEqual(rows[0]["status"], "FAIL")
        self.assertEqual(rows[0]["detail"], "Base detail.")
        self.assertEqual(rows[1]["status"], "PASS")
        self.assertIn("GetSysColor", rows[1]["detail"])
        self.assertIn("forced-colors-live/live-aquatic-syscolors.json", rows[1]["evidence"])


if __name__ == "__main__":
    unittest.main()
