"""Regression tests for the dev inspector runner case."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from checks import check_inspector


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


if __name__ == "__main__":
    unittest.main()
