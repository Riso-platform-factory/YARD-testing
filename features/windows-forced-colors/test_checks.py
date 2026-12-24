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
        self.assertEqual(features_mod.issue_matrix([feature]), [])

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

    def test_logs_allows_only_exact_case_tab_click_slug_in_streams(self):
        for slug in sorted(checks.THEME_CASE_SLUGS):
            for os_name in ("linux", "windows"):
                for stream in ("stdout", "stderr"):
                    for scenario, tab_id, suffix, passes in (
                        ("exact", slug, "", True),
                        ("elsewhere", slug, f" selected {slug}", False),
                        ("id-prefix", f"other-{slug}", "", False),
                        ("id-suffix", f"{slug}-other", "", False),
                        ("other-id", "other", f" selected {slug}", False),
                        ("color", slug, " #000000", False),
                    ):
                        with self.subTest(slug=slug, os=os_name, stream=stream, scenario=scenario):
                            home = self.root / slug / os_name / stream / scenario / "home"
                            records = base_fixed_records(slug)
                            records.insert(-2, dict(
                                kind="group-start", t=50, id=10, parent=1,
                                name="tab-click", fields={"id": slug}, thread="main",
                            ))
                            records.insert(-2, dict(kind="group-end", t=51, id=10, outcome="success"))
                            line = (
                                f"  1.000s ✓ [app-running > tab-click{{id={tab_id}}} "
                                "> tour-stop{tour=windows_forced_colors_tour, reason=case} "
                                f"> a11y-preferences-restore > a11y-apply{{forced_colors=false}}]{suffix}\n"
                            )
                            write_trace(home, records, **{stream: line})
                            if passes:
                                checks.check_logs(slug, home, os_name=os_name)
                            else:
                                with self.assertRaisesRegex(AssertionError, "log privacy violations"):
                                    checks.check_logs(slug, home, os_name=os_name)

    def test_logs_allows_s45_tour_case_span_and_windows_case_button_and_shutdown_stop(self):
        # 1. Fixed case with S45 tour-case span (Linux/Windows) + Windows trigger=notification + shutdown tour-stop restore.
        for slug in ("aquatic", "desert", "dusk", "night-sky", "custom"):
            with self.subTest(slug=slug):
                home = self.root / f"forced-colors-{slug}" / "home"
                records = [
                    dict(kind="run-start", t=10, name="yard", version="0.1.0", identifier="vn.risotech.yard", os="windows"),
                    dict(kind="group-start", t=20, id=1, parent=None, name="app-startup", fields={}, thread="main"),
                    dict(kind="group-start", t=22, id=2, parent=1, name="a11y-preferences", fields={"source": "windows"}, thread="main"),
                    dict(kind="line", t=23, group=2, level="DEBUG", target="yard_ui::a11y_preferences", message="",
                         fields={"trigger": "startup", "available": False, "changed": False}),
                    dict(kind="group-start", t=24, id=3, parent=2, name="a11y-apply",
                         fields={"forced_colors": False, "high_contrast": False}, thread="main"),
                    dict(kind="group-end", t=25, id=3, outcome="success"),
                    dict(kind="group-end", t=26, id=2, outcome="success"),
                    dict(kind="group-start", t=30, id=5, parent=1, name="windows-forced-colors-tour-init",
                         fields={"case": slug}, thread="main"),
                    dict(kind="group-end", t=31, id=5, outcome="success"),
                    dict(kind="group-start", t=40, id=10, parent=None, name="tour-case",
                         fields={"tour": "windows_forced_colors_tour", "case": slug}, thread="main"),
                    dict(kind="group-start", t=41, id=11, parent=10, name="windows-forced-colors-tour-init",
                         fields={"case": slug}, thread="main"),
                    dict(kind="group-end", t=42, id=11, outcome="success"),
                    dict(kind="group-start", t=43, id=12, parent=10, name="a11y-preferences",
                         fields={"source": "test"}, thread="main"),
                    dict(kind="line", t=44, group=12, level="DEBUG", target="yard_ui::a11y_preferences", message="",
                         fields={"trigger": "notification", "available": True, "changed": True}),
                    dict(kind="group-start", t=45, id=13, parent=12, name="a11y-apply",
                         fields={"forced_colors": True, "high_contrast": True}, thread="main"),
                    dict(kind="group-start", t=46, id=14, parent=13, name="color-snapshot",
                         fields={"theme": "One Dark", "forced_colors": True}, thread="main"),
                    dict(kind="group-end", t=47, id=14, outcome="success"),
                    dict(kind="group-end", t=48, id=13, outcome="success"),
                    dict(kind="group-end", t=49, id=12, outcome="success"),
                    dict(kind="group-end", t=50, id=10, outcome="success"),
                    dict(kind="group-start", t=60, id=20, parent=None, name="tour-stop",
                         fields={"tour": "windows_forced_colors_tour", "reason": "close"}, thread="main"),
                    dict(kind="group-start", t=61, id=21, parent=20, name="a11y-preferences",
                         fields={"source": "windows"}, thread="main"),
                    dict(kind="line", t=62, group=21, level="DEBUG", target="yard_ui::a11y_preferences", message="",
                         fields={"trigger": "startup", "available": False, "changed": False}),
                    dict(kind="group-start", t=63, id=22, parent=21, name="a11y-apply",
                         fields={"forced_colors": False, "high_contrast": False}, thread="main"),
                    dict(kind="group-start", t=64, id=23, parent=22, name="color-snapshot",
                         fields={"theme": "One Dark", "forced_colors": False}, thread="main"),
                    dict(kind="group-end", t=65, id=23, outcome="success"),
                    dict(kind="group-end", t=66, id=22, outcome="success"),
                    dict(kind="group-end", t=67, id=21, outcome="success"),
                    dict(kind="group-end", t=68, id=20, outcome="success"),
                    dict(kind="group-end", t=70, id=1, outcome="success"),
                    dict(kind="run-end", t=71),
                ]
                stderr = (
                    f"  1.000s ▶ [app-running > tour-case{{tour=windows_forced_colors_tour, case={slug}}} "
                    f"> a11y-preferences{{source=test}} > a11y-apply{{forced_colors=true}}]\n"
                )
                write_trace(home, records, stderr=stderr)
                checks.check_logs(slug, home, os_name="windows")

                if slug in checks.THEME_CASE_SLUGS:
                    # Same case name in a different span or outside tour-case still fails privacy.
                    bad_stderr = (
                        f"  1.000s ▶ [app-running > tour-case{{tour=other_tour, case={slug}}} "
                        f"> a11y-preferences{{source=test}}]\n"
                    )
                    write_trace(home, records, stderr=bad_stderr)
                    with self.assertRaisesRegex(AssertionError, "log privacy violations"):
                        checks.check_logs(slug, home, os_name="windows")

        # 2. Unavailable case with Windows trigger=notification under source=test and shutdown tour-stop restore.
        home = self.root / "forced-colors-unavailable-s45" / "home"
        records = [
            dict(kind="run-start", t=10, name="yard", version="0.1.0", identifier="vn.risotech.yard", os="windows"),
            dict(kind="group-start", t=20, id=1, parent=None, name="app-startup", fields={}, thread="main"),
            dict(kind="group-start", t=30, id=5, parent=1, name="windows-forced-colors-tour-init",
                 fields={"case": "unavailable"}, thread="main"),
            dict(kind="group-end", t=31, id=5, outcome="success"),
            dict(kind="group-start", t=40, id=10, parent=None, name="tour-case",
                 fields={"tour": "windows_forced_colors_tour", "case": "unavailable"}, thread="main"),
            dict(kind="group-start", t=41, id=11, parent=10, name="windows-forced-colors-tour-init",
                 fields={"case": "unavailable"}, thread="main"),
            dict(kind="group-end", t=42, id=11, outcome="success"),
            dict(kind="group-start", t=43, id=12, parent=10, name="a11y-preferences",
                 fields={"source": "test"}, thread="main"),
            dict(kind="line", t=44, group=12, level="WARN", target="yard_ui::a11y_preferences",
                 message=checks.UNAVAILABLE_WARN, fields={}),
            dict(kind="line", t=45, group=12, level="DEBUG", target="yard_ui::a11y_preferences", message="",
                 fields={"trigger": "notification", "available": False, "changed": False}),
            dict(kind="group-start", t=46, id=13, parent=12, name="a11y-apply",
                 fields={"forced_colors": False, "high_contrast": True}, thread="main"),
            dict(kind="group-start", t=47, id=14, parent=13, name="color-snapshot",
                 fields={"theme": "Dark High Contrast", "forced_colors": False}, thread="main"),
            dict(kind="group-end", t=48, id=14, outcome="success"),
            dict(kind="group-end", t=49, id=13, outcome="success"),
            dict(kind="group-end", t=50, id=12, outcome="success"),
            dict(kind="group-end", t=51, id=10, outcome="success"),
            dict(kind="group-start", t=60, id=20, parent=None, name="tour-stop",
                 fields={"tour": "windows_forced_colors_tour", "reason": "close"}, thread="main"),
            dict(kind="group-start", t=61, id=21, parent=20, name="a11y-preferences",
                 fields={"source": "windows"}, thread="main"),
            dict(kind="line", t=62, group=21, level="DEBUG", target="yard_ui::a11y_preferences", message="",
                 fields={"trigger": "startup", "available": False, "changed": False}),
            dict(kind="group-start", t=63, id=22, parent=21, name="a11y-apply",
                 fields={"forced_colors": False, "high_contrast": False}, thread="main"),
            dict(kind="group-start", t=64, id=23, parent=22, name="color-snapshot",
                 fields={"theme": "One Dark", "forced_colors": False}, thread="main"),
            dict(kind="group-end", t=65, id=23, outcome="success"),
            dict(kind="group-end", t=66, id=22, outcome="success"),
            dict(kind="group-end", t=67, id=21, outcome="success"),
            dict(kind="group-end", t=68, id=20, outcome="success"),
            dict(kind="group-end", t=70, id=1, outcome="success"),
            dict(kind="run-end", t=71),
        ]
        warn_diag = f"2026-12-15T00:00:01Z WARN  [yard_ui::a11y_preferences] {checks.UNAVAILABLE_WARN}\n"
        write_trace(home, records, yard_log=warn_diag)
        checks.check_logs("unavailable", home, os_name="windows")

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

    def test_check_text_box_passes_windowtext_and_rejects_defects(self):
        for slug, roles in checks.FIXED_PALETTES.items():
            pal = [rgb_tuple(v) for v in roles]
            win_rgb, wt_rgb, _, _, hl_rgb, hlt_rgb, _, _ = pal
            with self.subTest(slug=slug):
                w, h = 120, 40
                # 1. Good WindowText glyphs with simulated ClearType subpixel fringe.
                pixels = bytearray(w * h * 3)
                draw_rect(pixels, w, h, 0, 0, w, h, win_rgb)
                draw_rect(pixels, w, h, 20, 12, 16, 4, wt_rgb)
                fringe = (wt_rgb[0], win_rgb[1], win_rgb[2])
                draw_rect(pixels, w, h, 19, 12, 1, 4, fringe)
                good_png = self.root / f"text-good-{slug}.png"
                good_png.write_bytes(encode_png_rgb(w, h, pixels))
                msg = checks.check_text_box(good_png, slug, (10, 6, 80, 24), label="sample")
                self.assertIn("verified text sample=", msg)

                # 2. Run 35 defect #1: near-black (#000000) glyphs fail in EVERY palette (including Desert).
                pixels = bytearray(w * h * 3)
                draw_rect(pixels, w, h, 0, 0, w, h, win_rgb)
                draw_rect(pixels, w, h, 20, 12, 16, 4, (0, 0, 0))
                black_png = self.root / f"text-black-{slug}.png"
                black_png.write_bytes(encode_png_rgb(w, h, pixels))
                with self.assertRaises(AssertionError):
                    checks.check_text_box(black_png, slug, (10, 6, 80, 24), label="secondary")

                # 3. Glyphs within a small distance of Window fail.
                near_win = tuple(max(0, c - 8) if c > 128 else min(255, c + 8) for c in win_rgb)
                pixels = bytearray(w * h * 3)
                draw_rect(pixels, w, h, 0, 0, w, h, win_rgb)
                draw_rect(pixels, w, h, 20, 12, 16, 4, near_win)
                near_png = self.root / f"text-near-{slug}.png"
                near_png.write_bytes(encode_png_rgb(w, h, pixels))
                with self.assertRaises(AssertionError):
                    checks.check_text_box(near_png, slug, (10, 6, 80, 24), label="faint")

                # 4. Run 35 defect #2: outlined File menu item whose interior glyphs are HighlightText/Window.
                fx, fy, fw, fh = 20, 6, 32, 22
                for mode in ("good", "invisible-fill", "highlight-text", "highlight-bg"):
                    pixels = bytearray(w * h * 3)
                    draw_rect(pixels, w, h, 0, 0, w, h, win_rgb)
                    # Draw WindowText focus outline at outer 1px edge of File box.
                    draw_rect(pixels, w, h, fx, fy, fw, fh, wt_rgb)
                    inner_bg = hl_rgb if mode == "highlight-bg" else win_rgb
                    draw_rect(pixels, w, h, fx + 1, fy + 1, fw - 2, fh - 2, inner_bg)
                    if mode == "good":
                        draw_rect(pixels, w, h, fx + 6, fy + 7, 16, 6, wt_rgb)
                    elif mode == "highlight-text":
                        draw_rect(pixels, w, h, fx + 6, fy + 7, 16, 6, hlt_rgb)
                    elif mode == "highlight-bg":
                        draw_rect(pixels, w, h, fx + 6, fy + 7, 16, 6, wt_rgb)
                    file_png = self.root / f"file-{slug}-{mode}.png"
                    file_png.write_bytes(encode_png_rgb(w, h, pixels))
                    if mode == "good":
                        checks.check_text_box(file_png, slug, (fx, fy, fw, fh), label="File", inset=4)
                    else:
                        with self.assertRaises(AssertionError):
                            checks.check_text_box(file_png, slug, (fx, fy, fw, fh), label="File", inset=4)

    def test_check_card_text_checks_all_secondary_labels_and_trims_dividers_and_indicator(self):
        def render_full_card(roles_ints, *, scale=1.0, bad_target=None, bad_color=(0, 0, 0)):
            s = lambda v: int(round(v * scale))
            w, h = s(700), s(420)
            pal = [rgb_tuple(v) for v in roles_ints]
            win_rgb, wt_rgb, _, bt_rgb, hl_rgb, hlt_rgb, _, _ = pal
            pixels = bytearray(w * h * 3)
            draw_rect(pixels, w, h, 0, 0, w, h, win_rgb)

            def fg(name):
                return bad_color if bad_target == name else wt_rgb

            # Title
            title_box = [s(16), s(12), s(160), s(20)]
            draw_rect(pixels, w, h, title_box[0] + s(2), title_box[1] + s(4), s(80), s(8), wt_rgb)

            # SectionHeader "System palette" with 1px WindowText bottom divider!
            sys_box = [s(16), s(40), s(400), s(24)]
            draw_rect(pixels, w, h, sys_box[0], sys_box[1] + s(4), s(80), s(8), fg("System palette"))
            draw_rect(pixels, w, h, sys_box[0], sys_box[1] + sys_box[3] - 1, sys_box[2], max(1, s(1)), wt_rgb)

            # 8 swatches (7 on row 1, 1 on row 2) + labels directly below each swatch.
            sw, sh, bw = s(32), s(24), max(1, s(1))
            positions = [
                (s(16) + i * s(84), s(74)) for i in range(7)
            ] + [(s(16), s(134))]
            for idx, (role, (sx, sy)) in enumerate(zip(checks.ROLES, positions)):
                draw_rect(pixels, w, h, sx, sy, sw, sh, wt_rgb)
                draw_rect(pixels, w, h, sx + bw, sy + bw, sw - 2 * bw, sh - 2 * bw, pal[idx])
                draw_rect(pixels, w, h, sx + s(2), sy + sh + s(8), s(40), s(8), fg(f"swatch:{role}"))

            # Status "Active system palette"
            status_box = [s(16), s(194), s(160), s(20)]
            draw_rect(pixels, w, h, status_box[0], status_box[1] + s(4), s(90), s(8), fg("Active system palette"))

            # SectionHeader "Control fixtures" with 1px WindowText bottom divider!
            ctrl_box = [s(16), s(224), s(400), s(24)]
            draw_rect(pixels, w, h, ctrl_box[0], ctrl_box[1] + s(4), s(80), s(8), fg("Control fixtures"))
            draw_rect(pixels, w, h, ctrl_box[0], ctrl_box[1] + ctrl_box[3] - 1, ctrl_box[2], max(1, s(1)), wt_rgb)

            # Checkbox with 16x16 indicator (Highlight fill + ButtonText border) + 6px gap + label.
            cb_box = [s(16), s(264), s(110), s(20)]
            ind = s(16)
            draw_rect(pixels, w, h, cb_box[0], cb_box[1] + s(2), ind, ind, bt_rgb)
            draw_rect(pixels, w, h, cb_box[0] + bw, cb_box[1] + s(2) + bw, ind - 2 * bw, ind - 2 * bw, hl_rgb)
            draw_rect(pixels, w, h, cb_box[0] + s(6), cb_box[1] + s(6), s(4), s(4), hlt_rgb)
            draw_rect(pixels, w, h, cb_box[0] + s(24), cb_box[1] + s(6), s(56), s(8), fg("Checkbox"))

            # Footer StatusLine
            footer_box = [s(16), s(310), s(340), s(20)]
            draw_rect(pixels, w, h, footer_box[0], footer_box[1] + s(4), s(200), s(8), fg(checks.CARD_FOOTER_TEXT))

            boxes = {
                "Windows forced colors": title_box,
                "System palette": sys_box,
                "Active system palette": status_box,
                "Control fixtures": ctrl_box,
                "Checkbox": cb_box,
                checks.CARD_FOOTER_TEXT: footer_box,
            }
            return encode_png_rgb(w, h, pixels), boxes

        # Passes on all palettes and scales (1.0 and 1.5).
        for slug in ("aquatic", "desert", "dusk", "night-sky", "custom"):
            for scale in (1.0, 1.5):
                with self.subTest(pass_slug=slug, scale=scale):
                    png_bytes, boxes = render_full_card(checks.FIXED_PALETTES[slug], scale=scale)
                    png = self.root / f"card-{slug}-{scale}.png"
                    boxes_json = self.root / f"boxes-{slug}-{scale}.json"
                    png.write_bytes(png_bytes)
                    boxes_json.write_text(json.dumps(boxes), encoding="utf-8")
                    msg = checks.check_card_text(png, slug, boxes_json, scale=scale)
                    self.assertIn("verified 13 card text labels", msg)

        # Fails when ANY single secondary text label is near-black (even with WindowText divider/indicator!).
        for slug in ("aquatic", "desert", "night-sky"):
            for target in (
                "swatch:Window",
                "swatch:Hotlight",
                "System palette",
                "Control fixtures",
                "Active system palette",
                "Checkbox",
                checks.CARD_FOOTER_TEXT,
            ):
                with self.subTest(fail_slug=slug, target=target):
                    png_bytes, boxes = render_full_card(
                        checks.FIXED_PALETTES[slug], scale=1.0, bad_target=target, bad_color=(0, 0, 0)
                    )
                    png = self.root / f"card-fail-{slug}-{target[:8]}.png"
                    boxes_json = self.root / f"boxes-fail-{slug}.json"
                    png.write_bytes(png_bytes)
                    boxes_json.write_text(json.dumps(boxes), encoding="utf-8")
                    with self.assertRaises(AssertionError):
                        checks.check_card_text(png, slug, boxes_json, scale=1.0)

    def test_find_and_check_resting_row_detects_highlight_hover_defect(self):
        for slug in ("aquatic", "desert", "dusk", "night-sky", "custom"):
            pal = [rgb_tuple(v) for v in checks.FIXED_PALETTES[slug]]
            win_rgb, wt_rgb, _, _, hl_rgb, hlt_rgb, _, _ = pal
            for scale in (1.0, 1.5):
                s = lambda v: int(round(v * scale))
                w, h = s(600), s(200)
                filled_bottom = s(30)
                switch_top = s(106)
                sel_rect = (s(16), s(40), s(400), s(24))
                rest_rect = (s(16), s(72), s(400), s(24))

                with self.subTest(slug=slug, scale=scale):
                    # Good hovered Resting row: Window background + 1px WindowText outline + WindowText glyphs.
                    pixels = bytearray(w * h * 3)
                    draw_rect(pixels, w, h, 0, 0, w, h, win_rgb)
                    draw_rect(pixels, w, h, *sel_rect, hl_rgb)
                    draw_rect(pixels, w, h, sel_rect[0] + s(8), sel_rect[1] + s(8), s(60), s(8), hlt_rgb)
                    # Hover outline around Resting row
                    rx, ry, rw, rh = rest_rect
                    draw_rect(pixels, w, h, rx, ry, rw, rh, wt_rgb)
                    bw = max(1, s(1))
                    draw_rect(pixels, w, h, rx + bw, ry + bw, rw - 2 * bw, rh - 2 * bw, win_rgb)
                    draw_rect(pixels, w, h, rx + s(8), ry + s(8), s(60), s(8), wt_rgb)

                    good_png = self.root / f"row-good-{slug}-{scale}.png"
                    good_png.write_bytes(encode_png_rgb(w, h, pixels))
                    found = checks.find_resting_row(good_png, slug, filled_bottom, switch_top, scale=scale)
                    self.assertEqual(found["selected_rect"], list(sel_rect))
                    hx, hy = found["hover_point"]
                    self.assertTrue(rx <= hx < rx + rw and ry <= hy < ry + rh)
                    msg = checks.check_resting_row(good_png, slug, found["resting_rect"], scale=scale)
                    self.assertIn("kept Window background", msg)

                    # Run 35 defect #3: hovered Resting row filled with Highlight + HighlightText!
                    draw_rect(pixels, w, h, rx, ry, rw, rh, hl_rgb)
                    draw_rect(pixels, w, h, rx + s(8), ry + s(8), s(60), s(8), hlt_rgb)
                    bad_png = self.root / f"row-bad-{slug}-{scale}.png"
                    bad_png.write_bytes(encode_png_rgb(w, h, pixels))
                    with self.assertRaisesRegex(AssertionError, "filled with Highlight"):
                        checks.check_resting_row(bad_png, slug, found["resting_rect"], scale=scale)

    def test_read_png_supports_16bit_rgb_and_fixed_palette_slugs(self):
        # Minimal 2x2 16-bit RGB PNG where high byte encodes (0x2D, 0x32, 0x36).
        w, h = 2, 2
        raw = bytearray()
        for _ in range(h):
            raw.append(0)
            for _ in range(w):
                raw.extend(struct.pack(">HHH", 0x2D2D, 0x3232, 0x3636))

        def chunk(kind, payload):
            crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
            return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

        ihdr = struct.pack(">IIBBBBB", w, h, 16, 2, 0, 0, 0)
        png = self.root / "rgb16.png"
        png.write_bytes(
            b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")
        )
        rw, rh, ch, rows = checks.read_png(png)
        self.assertEqual((rw, rh, ch), (2, 2, 3))
        self.assertEqual(checks.pixel_rgb(rows, ch, 1, 1), (0x2D, 0x32, 0x36))
        self.assertEqual(checks.load_palette("dusk")["Window"], (0x2D, 0x32, 0x36))


if __name__ == "__main__":
    unittest.main()
