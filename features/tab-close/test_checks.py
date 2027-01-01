"""Unit tests for tab-close prompt matching, snapshots, and lifecycle trace checks."""

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks

REAL_CANCEL_DIALOG_TSV = "\n".join([
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
    "1\t1\t0\t0\t0\t0\t0\t0\t1120\t400\t-1\t",
    "2\t1\t1\t0\t0\t0\t116\t154\t233\t26\t-1\t",
    "3\t1\t1\t1\t0\t0\t116\t154\t233\t26\t-1\t",
    "4\t1\t1\t1\t1\t0\t116\t154\t233\t26\t-1\t",
    "5\t1\t1\t1\t1\t1\t116\t154\t86\t26\t96.018242\tClose",
    "5\t1\t1\t1\t1\t2\t213\t154\t57\t26\t96.685028\tthis",
    "5\t1\t1\t1\t1\t3\t281\t154\t68\t26\t96.657204\ttab?",
    "2\t1\t2\t0\t0\t0\t913\t228\t83\t20\t-1\t",
    "3\t1\t2\t1\t0\t0\t806\t220\t190\t36\t-1\t",
    "4\t1\t2\t1\t1\t0\t913\t228\t83\t20\t-1\t",
    "5\t1\t2\t1\t1\t1\t913\t228\t83\t20\t96.135956\tCancel",
])


def _load_atspi_module():
    path = Path(__file__).resolve().parent / "linux-atspi.py"
    spec = importlib.util.spec_from_file_location("tab_close_linux_atspi", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tsv_row(line_num, left, top, width, height, text, word_num=1):
    return f"5\t1\t1\t1\t{line_num}\t{word_num}\t{left}\t{top}\t{width}\t{height}\t95\t{text}"


def _write_trace(home, records):
    logs = Path(home) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "lifecycle.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records),
        encoding="utf-8",
    )


def _valid_trace():
    return [
        {"kind": "group-start", "id": 1, "name": "tab-close", "fields": {"node": "gamma", "by": "key"}},
        {"kind": "line", "group": 1, "level": "INFO", "message": "cannot remove required node", "fields": {"node": "gamma"}},
        {"kind": "group-start", "id": 2, "name": "tab-close", "fields": {"node": "ask", "by": "key"}},
        {"kind": "line", "group": 2, "level": "DEBUG", "message": "prompted", "fields": {"extension": "layout_tour"}},
        {"kind": "line", "group": 2, "level": "DEBUG", "message": "guard answered", "fields": {"node": "ask", "allowed": False}},
        {"kind": "line", "group": 2, "level": "INFO", "message": "tab close refused", "fields": {"node": "ask"}},
        {"kind": "group-start", "id": 3, "name": "tab-close", "fields": {"node": "ask", "by": "key"}},
        {"kind": "line", "group": 3, "level": "DEBUG", "message": "prompted", "fields": {"extension": "layout_tour"}},
        {"kind": "line", "group": 3, "level": "DEBUG", "message": "guard answered", "fields": {"node": "ask", "allowed": True}},
        {"kind": "line", "group": 3, "level": "DEBUG", "message": "tab close", "fields": {"node": "ask"}},
        {"kind": "group-start", "id": 4, "name": "tab-close", "fields": {"node": "refuse", "by": "key"}},
        {"kind": "line", "group": 4, "level": "DEBUG", "message": "guard answered", "fields": {"node": "refuse", "allowed": False}},
        {"kind": "line", "group": 4, "level": "INFO", "message": "tab close refused", "fields": {"node": "refuse"}},
        {"kind": "group-start", "id": 5, "name": "tab-close", "fields": {"node": "alpha", "by": "key"}},
        {"kind": "line", "group": 5, "level": "DEBUG", "message": "tab close", "fields": {"node": "alpha"}},
        {"kind": "group-start", "id": 6, "name": "tab-close", "fields": {"node": "beta", "by": "key"}},
        {"kind": "line", "group": 6, "level": "DEBUG", "message": "tab close", "fields": {"node": "beta"}},
        {"kind": "group-start", "id": 7, "name": "tab-reopen", "fields": {}},
        {"kind": "line", "group": 7, "level": "DEBUG", "message": "tab reopened", "fields": {"node": "beta"}},
        {"kind": "group-start", "id": 8, "name": "tab-reopen", "fields": {}},
        {"kind": "line", "group": 8, "level": "DEBUG", "message": "tab reopened", "fields": {"node": "alpha"}},
        {"kind": "group-start", "id": 9, "name": "tab-reopen", "fields": {}},
        {"kind": "line", "group": 9, "level": "DEBUG", "message": "tab reopened", "fields": {"node": "ask"}},
        {"kind": "group-start", "id": 10, "name": "tab-reopen", "fields": {}},
        {"kind": "line", "group": 10, "level": "INFO", "message": "no closed tabs", "fields": {}},
    ]


class TabCloseChecksTests(unittest.TestCase):
    def test_prompt_button_matches_horizontal_bottom_right_row_and_tolerates_ocr_glitch(self):
        header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
        tsv_separate_lines = "\n".join([
            header,
            _tsv_row(1, 116, 154, 86, 26, "Close", 1),
            _tsv_row(1, 213, 154, 57, 26, "this", 2),
            _tsv_row(1, 281, 154, 68, 26, "tab?", 3),
            _tsv_row(2, 816, 228, 70, 20, "Close"),
            _tsv_row(3, 913, 228, 83, 20, "Caneel"),
        ])
        self.assertEqual(checks.find_prompt_button(tsv_separate_lines, "Close"), (425, 119))
        self.assertEqual(checks.find_prompt_button(tsv_separate_lines, "Cancel"), (477, 119))

        tsv_shared_line = "\n".join([
            header,
            _tsv_row(1, 116, 154, 86, 26, "Close", 1),
            _tsv_row(1, 213, 154, 57, 26, "this", 2),
            _tsv_row(1, 281, 154, 68, 26, "tab?", 3),
            _tsv_row(2, 816, 228, 70, 20, "Close", 1),
            _tsv_row(2, 913, 228, 83, 20, "Cancel", 2),
        ])
        self.assertEqual(checks.find_prompt_button(tsv_shared_line, "Close"), (425, 119))
        self.assertEqual(checks.find_prompt_button(tsv_shared_line, "Cancel"), (477, 119))

    def test_prompt_button_rejects_missing_focused_word_from_real_run_tsv(self):
        with self.assertRaisesRegex(ValueError, "expected one button 'Close' below prompt, found 0"):
            checks.find_prompt_button(REAL_CANCEL_DIALOG_TSV, "Cancel")

    def test_prompt_button_rejects_stacked_or_swapped_buttons(self):
        header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
        stacked = "\n".join([
            header,
            _tsv_row(1, 200, 100, 100, 30, "Close", 1),
            _tsv_row(1, 310, 100, 70, 30, "this", 2),
            _tsv_row(1, 390, 100, 70, 30, "tab?", 3),
            _tsv_row(2, 280, 200, 100, 30, "Close"),
            _tsv_row(3, 275, 280, 110, 30, "Cancel"),
        ])
        with self.assertRaisesRegex(ValueError, "horizontal row"):
            checks.find_prompt_button(stacked, "Cancel")

        swapped = "\n".join([
            header,
            _tsv_row(1, 116, 154, 86, 26, "Close", 1),
            _tsv_row(1, 213, 154, 57, 26, "this", 2),
            _tsv_row(1, 281, 154, 68, 26, "tab?", 3),
            _tsv_row(2, 816, 228, 83, 20, "Cancel"),
            _tsv_row(3, 913, 228, 70, 20, "Close"),
        ])
        with self.assertRaisesRegex(ValueError, "out of order"):
            checks.find_prompt_button(swapped, "Cancel")

    def test_verify_tabs_snapshot_accepts_utf8_bom_and_rejects_empty_real_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            bom_ok = Path(tmp) / "tabs-ok.json"
            bom_ok.write_bytes(b"\xef\xbb\xbf" + json.dumps(checks.INITIAL_TABS).encode("utf-8") + b"\r\n")
            checks.verify_tabs_snapshot(bom_ok, checks.INITIAL_TABS)

            real_empty = Path(tmp) / "tabs-initial.json"
            real_empty.write_bytes(b"\xef\xbb\xbf[]\r\n")
            with self.assertRaisesRegex(AssertionError, r"got \[\]"):
                checks.verify_tabs_snapshot(real_empty, checks.INITIAL_TABS)

    def test_atspi_select_prompt_button_requires_unique_dialog_and_both_buttons(self):
        atspi = _load_atspi_module()
        close_btn = object()
        cancel_btn = object()
        dialogs = [
            (
                "dialog",
                "Close this tab?",
                object(),
                [
                    ("push button", "Close", close_btn),
                    ("push button", "Cancel", cancel_btn),
                ],
            )
        ]
        self.assertIs(atspi.select_prompt_button(dialogs, "Close this tab?", ["Close", "Cancel"], "Close"), close_btn)
        self.assertIs(atspi.select_prompt_button(dialogs, "Close this tab?", ["Close", "Cancel"], "Cancel"), cancel_btn)

        missing_close = [
            ("dialog", "Close this tab?", object(), [("push button", "Cancel", cancel_btn)])
        ]
        with self.assertRaisesRegex(ValueError, "expected one button 'Close'"):
            atspi.select_prompt_button(missing_close, "Close this tab?", ["Close", "Cancel"], "Cancel")

        dup_close = [
            (
                "dialog",
                "Close this tab?",
                object(),
                [
                    ("push button", "Close", close_btn),
                    ("push button", "Close", object()),
                    ("push button", "Cancel", cancel_btn),
                ],
            )
        ]
        with self.assertRaisesRegex(ValueError, "expected one button 'Close' in dialog 'Close this tab\\?', found 2"):
            atspi.select_prompt_button(dup_close, "Close this tab?", ["Close", "Cancel"], "Close")

        with self.assertRaisesRegex(ValueError, "expected one dialog"):
            atspi.select_prompt_button([], "Close this tab?", ["Close", "Cancel"], "Close")

    def test_verify_trace_passes_complete_sequence_and_rejects_missing_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            _write_trace(home, _valid_trace())
            checks.verify_trace(home)

            bad = [r for r in _valid_trace() if not (r.get("message") == "no closed tabs")]
            _write_trace(home, bad)
            with self.assertRaises(AssertionError):
                checks.verify_trace(home)

    def test_driver_uses_atspi_prompt_and_utf8_no_bom_tab_snapshots(self):
        root = Path(__file__).resolve().parent
        windows = (root / "windows.ps1").read_text(encoding="utf-8")
        linux = (root / "linux.sh").read_text(encoding="utf-8")
        self.assertNotIn("$featureRoot", windows)
        self.assertIn("Join-Path $PSScriptRoot '../i18n/checks.py'", windows)
        self.assertIn("return @{ names = $names }", windows)
        self.assertIn("System.Text.UTF8Encoding($false)", windows)
        self.assertIn("answer-prompt", linux)
        self.assertNotIn("tc_prompt_point", linux)


if __name__ == "__main__":
    unittest.main()
