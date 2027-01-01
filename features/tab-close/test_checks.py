"""Unit tests for tab-close prompt OCR matching and lifecycle trace checks."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks


def _tsv_row(line_num, left, top, width, height, text):
    return f"5\t1\t1\t1\t{line_num}\t1\t{left}\t{top}\t{width}\t{height}\t95\t{text}"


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
    def test_prompt_button_skips_question_heading_and_tolerates_ocr_glitch(self):
        header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
        tsv = "\n".join([
            header,
            _tsv_row(1, 200, 100, 100, 30, "Close"),
            _tsv_row(1, 310, 100, 70, 30, "this"),
            _tsv_row(1, 390, 100, 70, 30, "tab?"),
            _tsv_row(2, 280, 200, 100, 30, "Close"),
            _tsv_row(3, 275, 280, 110, 30, "Caneel"),
        ])
        self.assertEqual(checks.find_prompt_button(tsv, "Close"), (165, 107))
        self.assertEqual(checks.find_prompt_button(tsv, "Cancel"), (165, 147))

    def test_verify_trace_passes_complete_sequence_and_rejects_missing_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            _write_trace(home, _valid_trace())
            checks.verify_trace(home)

            bad = [r for r in _valid_trace() if not (r.get("message") == "no closed tabs")]
            _write_trace(home, bad)
            with self.assertRaises(AssertionError):
                checks.verify_trace(home)

    def test_driver_paths_and_dialog_crop_size(self):
        root = Path(__file__).resolve().parent
        windows = (root / "windows.ps1").read_text(encoding="utf-8")
        linux = (root / "linux.sh").read_text(encoding="utf-8")
        self.assertNotIn("$featureRoot", windows)
        self.assertIn("Join-Path $PSScriptRoot '../i18n/checks.py'", windows)
        self.assertIn("crop_w=1120 crop_h=400", linux)


if __name__ == "__main__":
    unittest.main()
