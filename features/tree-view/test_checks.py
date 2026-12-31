"""Unit tests for tree-view edit checks (#183)."""

import json
from pathlib import Path
import tempfile
import unittest

from checks import (
    FIVE_EDIT_ROWS,
    LOADED_ROWS,
    MOVED_ROWS,
    PRIVATE_NODE_NAMES,
    REMOVED_ROWS,
    RENAMED_ROW,
    RENAMED_ROWS,
    check_privacy,
    check_refresh_trace,
    check_rows,
    check_tree_edit_trace,
    is_selected,
)

FEATURE = Path(__file__).resolve().parent


def row(name, selected=False, description=""):
    return dict(name=name, selected=selected, description=description)


class TreeEditCheckTests(unittest.TestCase):
    def test_selection_accepts_native_state_or_active_description_not_unselected(self):
        self.assertTrue(is_selected(row("Design", selected=True)))
        self.assertTrue(is_selected(row("Design", selected=False, description="Level 2, selected")))
        self.assertFalse(is_selected(row("Design", selected=False, description="Level 2, unselected")))
        self.assertFalse(is_selected(row("Design", selected=True, description="Level 2, unselected")))
        self.assertFalse(is_selected(row("Design", selected=False)))

    def test_rows_verify_order_count_selection_and_reject_loading(self):
        check_rows([row(n) for n in LOADED_ROWS], "loaded")
        check_rows([row(n) for n in FIVE_EDIT_ROWS], "five-edits")
        check_rows(
            [row(n, selected=(n == RENAMED_ROW)) for n in RENAMED_ROWS],
            "renamed",
            RENAMED_ROW,
        )
        check_rows(
            [row(n, selected=(n == RENAMED_ROW)) for n in MOVED_ROWS],
            "moved",
            RENAMED_ROW,
        )
        check_rows([row(n) for n in REMOVED_ROWS], "removed")
        check_rows([row(n) for n in REMOVED_ROWS], "refreshed")

        with self.assertRaises(ValueError):
            check_rows([row(n) for n in LOADED_ROWS], "five-edits")
        with self.assertRaises(ValueError):
            check_rows([row(n, selected=False) for n in MOVED_ROWS], "moved", RENAMED_ROW)
        with self.assertRaises(ValueError):
            check_rows([row(n) for n in [*REMOVED_ROWS[:-1], "Loading..."]], "refreshed")

    def test_tree_edit_trace_requires_single_matching_group_and_debug_line(self):
        records = [
            dict(kind="group-start", id=1, name="tree-edit", fields=dict(edits=1)),
            dict(kind="line", group=1, level="DEBUG", message="tree edits applied"),
            dict(kind="group-start", id=2, name="tree-edit", fields=dict(edits=5)),
            dict(kind="line", group=2, level="DEBUG", message="tree edits applied"),
        ]
        self.assertIn("edits=5", check_tree_edit_trace(records, 2, 5))
        with self.assertRaises(ValueError):
            check_tree_edit_trace(records, 0, 5)
        with self.assertRaises(ValueError):
            check_tree_edit_trace(records, 2, 1)
        with self.assertRaises(ValueError):
            check_tree_edit_trace(records[:3], 2, 5)

        recorded = [
            dict(kind="group-start", id=3, name="tree-edit", fields={}),
            dict(kind="line", group=3, level="DEBUG", message="fields recorded", fields=dict(edits=5)),
            dict(kind="line", group=3, level="DEBUG", message="tree edits applied", fields={}),
        ]
        self.assertIn("edits=5", check_tree_edit_trace(recorded, 0, 5))
        with self.assertRaises(ValueError):
            check_tree_edit_trace(recorded, 0, 1)
        with self.assertRaises(ValueError):
            check_tree_edit_trace([recorded[0], recorded[2]], 0, 5)
        # A 'fields recorded' line for another group must not satisfy this group.
        wrong_group = [
            recorded[0],
            dict(kind="line", group=99, level="DEBUG", message="fields recorded", fields=dict(edits=5)),
            recorded[2],
        ]
        with self.assertRaises(ValueError):
            check_tree_edit_trace(wrong_group, 0, 5)

    def test_refresh_trace_requires_single_tree_set_roots(self):
        records = [
            dict(kind="group-start", id=1, name="tree-set-roots", fields=dict(roots=1)),
        ]
        self.assertIn("roots=1", check_refresh_trace(records, 0))
        with self.assertRaises(ValueError):
            check_refresh_trace([dict(kind="group-start", id=1, name="tree-set-roots", fields=dict(roots=0))], 0)
        with self.assertRaises(ValueError):
            check_refresh_trace(records * 2, 0)

    def test_privacy_rejects_every_node_name_in_diagnostic_or_trace_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / "logs"
            logs.mkdir()
            (logs / "yard.log").write_text("ok\n", encoding="utf-8")
            (logs / "lifecycle.jsonl").write_text(
                json.dumps(dict(kind="group-start", id=1, name="tree-edit", fields=dict(edits=5))) + "\n",
                encoding="utf-8",
            )
            check_privacy(tmp)
            for name in PRIVATE_NODE_NAMES:
                with self.subTest(name=name):
                    (logs / "yard.log").write_text(f"leaked {name}\n", encoding="utf-8")
                    with self.assertRaises(ValueError):
                        check_privacy(tmp)
            (logs / "yard.log").write_text("ok\n", encoding="utf-8")
            (logs / "lifecycle.jsonl").write_text('{"message":"Engineering"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                check_privacy(tmp)

    def test_manifest_lists_edit_case_on_both_systems(self):
        manifest = json.loads((FEATURE / "feature.json").read_text(encoding="utf-8"))
        for system in ("linux", "windows"):
            self.assertIn("tree-view-edit", manifest["cases"][system])
        self.assertEqual(manifest["runner"]["tree-view-edit"]["value"], "edit")
