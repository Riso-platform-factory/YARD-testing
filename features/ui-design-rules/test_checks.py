"""Regression tests for tour cards and the dev inspector."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from checks import check_close_hover, check_inspector, check_narrow, check_tour_card


class TourCardChecks(unittest.TestCase):
    def setUp(self):
        # Run the pixel checks on a grayscale card with a real four-sided frame.
        self.rows = [bytearray([60]) * 960 for _ in range(300)]
        self.paint(64, 95, 72, 12)       # Headline
        self.paint(64, 119, 96, 9)       # hint
        self.paint(64, 145, 40, 9)       # SectionHeader
        self.paint(64, 164, 544, 1, 54)  # divider
        self.paint(64, 173, 544, 33, 90)
        self.paint(65, 174, 542, 31, 40)
        self.paint(68, 220, 32, 10)      # button label
        self.title = dict(role="heading", name="Text area", x=64, y=88, w=544, h=26)
        self.section = dict(role="heading", name="Notes", x=64, y=139, w=544, h=26)
        field = dict(role="entry", name="Notes", x=73, y=178, w=526, h=23)
        button = dict(role="push button", name="Clear", x=64, y=214, w=40, h=23)
        self.spec = dict(
            mode="dark", origin=dict(x=0, y=0), window=dict(x=0, y=0, w=960, h=300),
            body_left=48, title_bar_bottom=32, headings=[self.section, self.title],
            fields=[field], controls=[field, button], other_text_boxes=[button],
        )

    def paint(self, x, y, w, h, value=220):
        for row in self.rows[y:y + h]:
            row[x:x + w] = bytes([value]) * w

    def check(self, check=check_tour_card):
        image = (len(self.rows[0]), len(self.rows), 1, self.rows)
        with patch("checks.read_png", return_value=image), patch("builtins.print"):
            check(["card.png", json.dumps(self.spec)])

    def test_first_heading_is_title_and_only_sections_need_dividers(self):
        self.check()
        self.paint(64, 164, 544, 1, 60)
        with self.assertRaisesRegex(SystemExit, "missing horizontal divider.*'Notes'"):
            self.check()

    def test_ink_outside_title_box_cannot_replace_title(self):
        self.paint(64, 95, 72, 12, 60)
        self.paint(64, 54, 72, 14)
        with self.assertRaisesRegex(SystemExit, "could not measure card title"):
            self.check()

    def test_section_hint_and_button_must_each_be_smaller_than_title(self):
        for x, y, width, height, error in (
            (64, 145, 40, 9, "section heading 'Notes'"),
            (64, 119, 96, 9, "subtitle/hint"),
            (68, 220, 32, 10, "control/body text"),
        ):
            with self.subTest(y=y):
                self.paint(x, y + height, width, 13 - height)
                with self.assertRaisesRegex(SystemExit, error):
                    self.check()
                self.paint(x, y + height, width, 13 - height, 60)

    def test_card_width_allows_two_pixels_for_rounding(self):
        for scale in (1, 1.25):
            with self.subTest(scale=scale):
                self.spec["scale"] = scale
                padding = round(16 * scale)
                self.spec["body_left"] = self.title["x"] - padding
                self.title["w"] = round(576 * scale) + 2 - 2 * padding
                self.check()
                self.title["w"] += 1
                with self.assertRaisesRegex(SystemExit, "card width .* exceeds"):
                    self.check()

    def test_overflowing_control_fails(self):
        self.spec["controls"].append(dict(name="Save", role="push button", x=640, y=214, w=50, h=23))
        with self.assertRaisesRegex(SystemExit, "control 'Save'.*outside card"):
            self.check()

    def test_card_must_start_at_body_edge(self):
        self.title["x"] += 100
        self.section["x"] += 100
        with self.assertRaisesRegex(SystemExit, "not start-aligned"):
            self.check()

    def test_cases_tabs_above_card_are_chrome_but_canvas_below_is_checked(self):
        self.paint(48, 32, 852, 32, 35)
        strip = dict(name="Cases", x=48, y=32, w=852, h=32)
        self.spec["controls"].append(strip)
        for heading, role in (("heading", "page tab list"), ("ControlType.Text", "ControlType.Tab")):
            with self.subTest(role=role):
                self.title["role"] = self.section["role"] = heading
                strip["role"] = role
                self.check()
        self.paint(660, 90, 200, 40)
        with self.assertRaisesRegex(SystemExit, "content leaked right"):
            self.check()

    def test_strip_requires_role_name_and_no_overlap_with_card(self):
        strip = dict(name="Cases", role="page tab list", x=48, y=32, w=852, h=32)
        for change in (dict(role="push button"), dict(name="Pages"), dict(y=41), dict(y=140)):
            with self.subTest(change=change), self.assertRaisesRegex(SystemExit, "outside card"):
                self.spec["controls"] = [dict(strip, **change)]
                self.check()

    def test_only_tabs_inside_cases_strip_are_exempt(self):
        strip = dict(name="Cases", role="page tab list", x=48, y=32, w=852, h=32)
        tab = dict(name="complete", role="page tab", x=650, y=32, w=104, h=32)
        self.spec["controls"] = [strip, tab]
        self.check()
        for change in (dict(role="push button"), dict(y=140), dict(x=810)):
            with self.subTest(change=change), self.assertRaisesRegex(SystemExit, "control 'complete'.*outside card"):
                self.spec["controls"] = [strip, dict(tab, **change)]
                self.check()

    def test_narrow_padding_sample_skips_cases_strip_only(self):
        self.spec["window"]["w"] = 360
        self.title["w"] = self.section["w"] = 280
        self.spec["controls"] = [dict(name="Cases", role="ControlType.Tab", x=48, y=32, w=312, h=32)]
        self.paint(48, 32, 312, 32, 30)
        self.check(check_narrow)
        self.paint(354, 120, 4, 10)
        with self.assertRaisesRegex(SystemExit, "overflowed into narrow card"):
            self.check(check_narrow)


def toggle(group_id):
    return [
        dict(kind="group-start", id=group_id, name="inspector-toggle", fields={}),
        dict(kind="line", group=group_id, level="DEBUG", message="inspector toggled", fields={}),
        dict(kind="group-end", id=group_id, outcome="success"),
    ]


class InspectorChecks(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.case = Path(directory.name)
        self.trace = self.case / "home/logs/lifecycle.jsonl"
        self.trace.parent.mkdir(parents=True)
        environment = patch.dict(os.environ, RESULTS=directory.name)
        environment.start()
        self.addCleanup(environment.stop)
        for state in ("before", "closed"):
            (self.case / f"inspector-{state}.txt").write_text("Context menu\n", encoding="utf-8")
        (self.case / "inspector-open.txt").write_text("Element inspector\n", encoding="utf-8")

    def write_trace(self, records):
        self.trace.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")

    def test_each_press_adds_one_toggle(self):
        self.write_trace([])
        check_inspector(self.case, "before")
        self.write_trace(toggle(1))
        check_inspector(self.case, "open")
        self.write_trace(toggle(1) + toggle(2))
        check_inspector(self.case, "closed")

    def test_stale_and_duplicate_events_do_not_prove_a_second_press(self):
        for records in (toggle(1), toggle(1) + [toggle(1)[1]], toggle(1) + toggle(2) + toggle(3)):
            with self.subTest(records=records), self.assertRaisesRegex(SystemExit, "expected toggle count 2"):
                self.write_trace(records)
                check_inspector(self.case, "closed")

    def test_requires_exact_debug_message_in_inspector_span(self):
        for index, field, value in ((0, "name", "other"), (1, "level", "INFO"),
                                    (1, "message", "inspector toggled twice")):
            with self.subTest(field=field), self.assertRaisesRegex(SystemExit, "expected toggle count 1"):
                records = toggle(1)
                records[index][field] = value
                self.write_trace(records)
                check_inspector(self.case, "open")

    def test_toggle_alone_does_not_prove_panel_opened(self):
        self.write_trace(toggle(1))
        (self.case / "inspector-open.txt").write_text("Context menu\n", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "heading missing"):
            check_inspector(self.case, "open")
        (self.case / "inspector-open-caption.txt").write_text("Element inspector\n", encoding="utf-8")
        check_inspector(self.case, "open")

    def test_second_trace_does_not_excuse_a_visible_panel(self):
        self.write_trace(toggle(1) + toggle(2))
        for suffix, text in (("-caption", "Pick element"), ("", "Element  inspector")):
            caption = self.case / f"inspector-closed{suffix}.txt"
            caption.write_text("Context menu\n" + text, encoding="utf-8")
            with self.subTest(suffix=suffix), self.assertRaisesRegex(SystemExit, "panel visible"):
                check_inspector(self.case, "closed")
            caption.unlink()

    def test_case_and_debug_target_are_enabled(self):
        feature = json.loads(Path(__file__).with_name("feature.json").read_text(encoding="utf-8"))
        self.assertIn("yard::dev::inspector", feature["lifecycle_targets"])
        for system in ("linux", "windows"):
            self.assertEqual(feature["cases"][system].count("ui-dev-inspector"), 1)


class CloseHoverChecks(unittest.TestCase):
    @staticmethod
    def image(bg, glyph=None):
        rows = [bytearray(bg) * 46 for _ in range(36)]
        if glyph is not None:
            for y in range(16, 20):
                rows[y][21 * 3:25 * 3] = bytes(glyph) * 4
        return (46, 36, 3, rows)

    def test_light_and_dark_require_system_red_and_white_glyph(self):
        for mode, rest_bg in (("light", (248, 248, 248)), ("dark", (24, 24, 24))):
            spec = json.dumps({"mode": mode, "origin": {"x": 0, "y": 0}, "button": {"x": 0, "y": 0, "w": 46, "h": 36}})
            rest = self.image(rest_bg)
            good = self.image((232, 17, 32), glyph=(255, 255, 255))
            with self.subTest(mode=mode, case="ok"), patch("checks.read_png", side_effect=[rest, good]), patch("builtins.print"):
                check_close_hover(["rest.png", "hover.png", spec])

            old_bg = (251, 223, 217) if mode == "light" else (74, 70, 81)
            old_hover = self.image(old_bg, glyph=(211, 97, 81))
            with self.subTest(mode=mode, case="old-theme-bg"), patch("checks.read_png", side_effect=[rest, old_hover]):
                with self.assertRaisesRegex(SystemExit, "#E81120"):
                    check_close_hover(["rest.png", "hover.png", spec])

            no_white = self.image((232, 17, 32))
            with self.subTest(mode=mode, case="missing-white-glyph"), patch("checks.read_png", side_effect=[rest, no_white]):
                with self.assertRaisesRegex(SystemExit, "white glyph"):
                    check_close_hover(["rest.png", "hover.png", spec])

            unchanged = self.image((232, 17, 32), glyph=(255, 255, 255))
            with self.subTest(mode=mode, case="unchanged"), patch("checks.read_png", side_effect=[unchanged, good]):
                with self.assertRaisesRegex(SystemExit, "barely changed"):
                    check_close_hover(["rest.png", "hover.png", spec])


if __name__ == "__main__":
    unittest.main()
