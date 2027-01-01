"""Unit tests for window-bars S47 Joined color sampling and trace checks."""

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks


def _write_png(path, width, height, fill_rgb, rects=()):
    rows = [bytearray(fill_rgb) * width for _ in range(height)]
    for x0, y0, x1, y1, rgb in rects:
        for y in range(max(0, y0), min(height, y1)):
            row = rows[y]
            for x in range(max(0, x0), min(width, x1)):
                row[x * 3:x * 3 + 3] = bytes(rgb)
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    Path(path).write_bytes(png)


class JoinedColorsTests(unittest.TestCase):
    def test_open_and_closed_left_sample_title_bar_middle_without_page_strip(self):
        mid_bg = (220, 220, 220)
        side_bg = (242, 242, 242)
        with tempfile.TemporaryDirectory() as tmp:
            open_png = Path(tmp) / "joined-open.png"
            _write_png(
                open_png,
                960,
                600,
                mid_bg,
                rects=[
                    (48, 0, 304, 600, side_bg),
                    (704, 0, 960, 600, side_bg),
                ],
            )
            spec_open = {
                "origin": {"x": 0, "y": 0},
                "title_bar": {"x": 0, "y": 0, "w": 960, "h": 36},
                "title_middle_item": {"x": 460, "y": 8, "w": 85, "h": 20},
                "status_bar": {"x": 0, "y": 564, "w": 960, "h": 36},
                "left_side_bar": {"x": 48, "y": 36, "w": 256, "h": 528},
                "right_side_bar": {"x": 704, "y": 36, "w": 256, "h": 528},
            }
            checks.check_joined_colors([str(open_png), "open", json.dumps(spec_open)])

            closed_png = Path(tmp) / "joined-closed-left.png"
            _write_png(
                closed_png,
                960,
                600,
                mid_bg,
                rects=[
                    (704, 0, 960, 600, side_bg),
                ],
            )
            spec_closed = {
                "origin": {"x": 0, "y": 0},
                "title_bar": {"x": 0, "y": 0, "w": 960, "h": 36},
                "title_middle_item": {"x": 360, "y": 8, "w": 85, "h": 20},
                "right_side_bar": {"x": 704, "y": 36, "w": 256, "h": 528},
                "status_bar": {"x": 0, "y": 564, "w": 960, "h": 36},
                "sample_left_x": 60,
            }
            checks.check_joined_colors([str(closed_png), "closed-left", json.dumps(spec_closed)])

    def test_joined_open_rejects_unmatched_title_bar_segment(self):
        mid_bg = (220, 220, 220)
        side_bg = (242, 242, 242)
        with tempfile.TemporaryDirectory() as tmp:
            bad_png = Path(tmp) / "plain-not-joined.png"
            # Side bars have side_bg, but title bar and status bar stay mid_bg.
            _write_png(
                bad_png,
                960,
                600,
                mid_bg,
                rects=[
                    (48, 36, 304, 564, side_bg),
                    (704, 36, 960, 564, side_bg),
                ],
            )
            spec = {
                "origin": {"x": 0, "y": 0},
                "title_bar": {"x": 0, "y": 0, "w": 960, "h": 36},
                "title_middle_item": {"x": 460, "y": 8, "w": 85, "h": 20},
                "status_bar": {"x": 0, "y": 564, "w": 960, "h": 36},
                "left_side_bar": {"x": 48, "y": 36, "w": 256, "h": 528},
                "right_side_bar": {"x": 704, "y": 36, "w": 256, "h": 528},
            }
            with self.assertRaises(SystemExit) as ctx:
                checks.check_joined_colors([str(bad_png), "open", json.dumps(spec)])
            self.assertIn("title bar over left side bar", str(ctx.exception))


class SearchSessionTraceTests(unittest.TestCase):
    def test_search_session_accepts_open_search_and_rejects_other_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            data_dir = home / "data"
            data_dir.mkdir(parents=True)
            (home / "logs").mkdir(parents=True)
            (home / "logs" / "lifecycle.jsonl").write_text("", encoding="utf-8")

            session = {"windows": [{"side_bars": [{"open": True, "view": "search", "width_rems": 16.0}, None]}]}
            (data_dir / "session.json").write_text(json.dumps(session), encoding="utf-8")
            checks.check_trace(["search-session", str(home)])

            closed = {"windows": [{"side_bars": [{"open": False, "view": "search", "width_rems": 16.0}, None]}]}
            (data_dir / "session.json").write_text(json.dumps(closed), encoding="utf-8")
            with self.assertRaises(SystemExit):
                checks.check_trace(["search-session", str(home)])

            tasks = {"windows": [{"side_bars": [{"open": True, "view": "tasks", "width_rems": 16.0}, None]}]}
            (data_dir / "session.json").write_text(json.dumps(tasks), encoding="utf-8")
            with self.assertRaises(SystemExit):
                checks.check_trace(["search-session", str(home)])


class WindowFrameChromeTests(unittest.TestCase):
    def test_inactive_title_bar_distinguishes_active_and_inactive_colors(self):
        with tempfile.TemporaryDirectory() as tmp:
            active = Path(tmp) / "active.png"
            inactive = Path(tmp) / "inactive.png"
            _write_png(active, 400, 120, (24, 24, 24))
            _write_png(inactive, 400, 120, (31, 31, 31))
            spec = {
                "sample_rect": {"x": 80, "y": 14, "w": 120, "h": 12},
                "expected_active": [24, 24, 24],
                "expected_inactive": [31, 31, 31],
            }
            checks.check_inactive_title_bar([str(active), str(inactive), json.dumps(spec)])

            with self.assertRaises(SystemExit):
                checks.check_inactive_title_bar([str(active), str(active), json.dumps(spec)])

    def test_caption_font_checks_scaled_height_and_close_red_hover(self):
        with tempfile.TemporaryDirectory() as tmp:
            rest = Path(tmp) / "rest.png"
            hover = Path(tmp) / "hover.png"
            _write_png(rest, 200, 80, (24, 24, 24))
            _write_png(
                hover,
                200,
                80,
                (24, 24, 24),
                rects=[
                    (154, 0, 200, 42, (232, 17, 32)),
                    (174, 18, 178, 22, (255, 255, 255)),
                ],
            )
            spec = {
                "scale": 1.0,
                "title_bar_h": 42,
                "origin": {"x": 0, "y": 0},
                "close_button": {"name": "Close", "x": 154, "y": 0, "w": 46, "h": 42},
                "buttons": [
                    {"name": "Minimize", "x": 62, "y": 0, "w": 46, "h": 42},
                    {"name": "Maximize", "x": 108, "y": 0, "w": 46, "h": 42},
                    {"name": "Close", "x": 154, "y": 0, "w": 46, "h": 42},
                ],
            }
            checks.check_caption_font([str(rest), str(hover), json.dumps(spec)])

            no_glyph = Path(tmp) / "no-glyph.png"
            _write_png(no_glyph, 200, 80, (24, 24, 24), rects=[(154, 0, 200, 42, (232, 17, 32))])
            with self.assertRaisesRegex(SystemExit, "white glyph"):
                checks.check_caption_font([str(rest), str(no_glyph), json.dumps(spec)])

            short = dict(spec, buttons=[dict(spec["buttons"][0], h=32), *spec["buttons"][1:]])
            with self.assertRaises(SystemExit) as ctx:
                checks.check_caption_font([str(rest), str(hover), json.dumps(short)])
            self.assertIn("Minimize", str(ctx.exception))

            bad_hover = Path(tmp) / "bad-hover.png"
            _write_png(bad_hover, 200, 80, (24, 24, 24), rects=[(154, 0, 200, 42, (74, 70, 81))])
            with self.assertRaises(SystemExit) as ctx:
                checks.check_caption_font([str(rest), str(bad_hover), json.dumps(spec)])
            self.assertIn("#E81120", str(ctx.exception))


class DriverRegressionTests(unittest.TestCase):
    def test_linux_atspi_describe_uses_read_atspi_text(self):
        import importlib.util
        import types

        root = Path(__file__).resolve().parent

        class FakeTextIface:
            def get_text(self, *args):
                raise TypeError("Atspi.Accessible.get_text() takes exactly 1 argument (3 given)")

        class FakeAtspiText:
            @staticmethod
            def get_character_count(iface):
                return 5

            @staticmethod
            def get_text(iface, start, end):
                assert (start, end) == (0, 5)
                return "hello"

        class FakeState:
            def contains(self, flag):
                return False

        class FakeNode:
            path = "/obj/1"

            def get_role_name(self):
                return "entry"

            def get_name(self):
                return "Search"

            def get_description(self):
                return ""

            def get_state_set(self):
                return FakeState()

            def get_component_iface(self):
                return None

            def get_text_iface(self):
                return FakeTextIface()

        fake_atspi = types.ModuleType("Atspi")
        fake_atspi.Text = FakeAtspiText
        fake_atspi.CoordType = types.SimpleNamespace(SCREEN=0)
        fake_atspi.StateType = types.SimpleNamespace(FOCUSED=1, EXPANDED=2, SELECTED=3)
        fake_glib = types.ModuleType("GLib")
        fake_glib.Error = RuntimeError
        fake_repo = types.ModuleType("gi.repository")
        fake_repo.Atspi = fake_atspi
        fake_repo.GLib = fake_glib
        fake_gi = types.ModuleType("gi")
        fake_gi.require_version = lambda *args: None
        fake_gi.repository = fake_repo

        old = {k: sys.modules.get(k) for k in ("gi", "gi.repository")}
        try:
            sys.modules["gi"] = fake_gi
            sys.modules["gi.repository"] = fake_repo
            spec = importlib.util.spec_from_file_location("wb_linux_atspi", root / "linux-atspi.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            info = mod.describe(FakeNode(), (0, 1))
        finally:
            for k, v in old.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
        self.assertEqual(info["text"], "hello")

    def test_restart_trace_and_windows_caption_button_lookup(self):
        root = Path(__file__).resolve().parent
        linux = (root / "linux.sh").read_text(encoding="utf-8")
        windows = (root / "windows.ps1").read_text(encoding="utf-8")
        self.assertNotIn("window-bars-tour-register --minimum 2", linux)
        self.assertNotIn("window-bars-tour-register --minimum 2", windows)
        self.assertNotIn("Where-Object { $_.name -ceq 'Close' }).Count -eq 1", windows)
        self.assertIn("$byName.ContainsKey('Close') -and $byName.Count -ge 3", windows)


if __name__ == "__main__":
    unittest.main()
