"""Unit tests for prompt OCR/AT-SPI checks, BOM snapshots, and driver helpers."""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]

CANCEL_DIALOG_TSV = "\n".join([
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


def _load(name, relpath):
    spec = importlib.util.spec_from_file_location(name, REPO / relpath)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tsv_row(line_num, left, top, width, height, text, word_num=1):
    return f"5\t1\t1\t1\t{line_num}\t{word_num}\t{left}\t{top}\t{width}\t{height}\t95\t{text}"


class PromptChecksTests(unittest.TestCase):
    def test_tab_close_prompt_tsv_and_bom_snapshot(self):
        tab_close = _load("tab_close_prompt_checks", "features/tab-close/checks.py")
        with self.assertRaisesRegex(ValueError, "expected one button 'Close' below prompt, found 0"):
            tab_close.find_prompt_button(CANCEL_DIALOG_TSV, "Cancel")

        header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
        tsv = "\n".join([
            header,
            _tsv_row(1, 116, 154, 86, 26, "Close", 1),
            _tsv_row(1, 213, 154, 57, 26, "this", 2),
            _tsv_row(1, 281, 154, 68, 26, "tab?", 3),
            _tsv_row(2, 816, 228, 70, 20, "Close", 1),
            _tsv_row(2, 913, 228, 83, 20, "Cancel", 2),
        ])
        self.assertEqual(tab_close.find_prompt_button(tsv, "Close"), (425, 119))
        self.assertEqual(tab_close.find_prompt_button(tsv, "Cancel"), (477, 119))

        with tempfile.TemporaryDirectory() as tmp:
            bom_valid = Path(tmp) / "tabs-valid.json"
            bom_valid.write_bytes(b"\xef\xbb\xbf" + json.dumps(tab_close.INITIAL_TABS).encode("utf-8") + b"\r\n")
            tab_close.verify_tabs_snapshot(bom_valid, tab_close.INITIAL_TABS)

            bom_empty = Path(tmp) / "tabs-initial.json"
            bom_empty.write_bytes(b"\xef\xbb\xbf[]\r\n")
            with self.assertRaisesRegex(AssertionError, r"got \[\]"):
                tab_close.verify_tabs_snapshot(bom_empty, tab_close.INITIAL_TABS)

    def test_tab_close_atspi_answer_prompt_helper(self):
        atspi = _load("tab_close_atspi_prompt_checks", "features/tab-close/linux-atspi.py")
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
        self.assertIs(atspi.select_prompt_button(dialogs, "Close this tab?", ["Close", "Cancel"], "Cancel"), cancel_btn)
        with self.assertRaisesRegex(ValueError, "expected one button 'Close'"):
            atspi.select_prompt_button(
                [("dialog", "Close this tab?", object(), [("push button", "Cancel", cancel_btn)])],
                "Close this tab?",
                ["Close", "Cancel"],
                "Cancel",
            )

    def test_close_guard_prompt_horizontal_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"RESULTS": tmp}):
                close_guard = _load("close_guard_prompt_checks", "features/close-guard/checks.py")
            header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
            horizontal_tsv = "\n".join([
                header,
                _tsv_row(1, 100, 120, 70, 26, "Save", 1),
                _tsv_row(1, 180, 120, 120, 26, "changes?", 2),
                _tsv_row(2, 600, 220, 60, 20, "Save", 1),
                _tsv_row(3, 690, 220, 65, 20, "Don't", 1),
                _tsv_row(3, 765, 220, 60, 20, "Save", 2),
                _tsv_row(4, 850, 220, 80, 20, "Cancel", 1),
            ])
            shared_line_tsv = "\n".join([
                header,
                _tsv_row(1, 100, 120, 70, 26, "Save", 1),
                _tsv_row(1, 180, 120, 120, 26, "changes?", 2),
                _tsv_row(2, 600, 220, 60, 20, "Save", 1),
                _tsv_row(2, 690, 220, 65, 20, "Don't", 2),
                _tsv_row(2, 765, 220, 60, 20, "Save", 3),
                _tsv_row(2, 850, 220, 80, 20, "Cancel", 4),
            ])
            swapped_tsv = "\n".join([
                header,
                _tsv_row(1, 100, 120, 70, 26, "Save", 1),
                _tsv_row(1, 180, 120, 120, 26, "changes?", 2),
                _tsv_row(2, 600, 220, 80, 20, "Cancel", 1),
                _tsv_row(3, 690, 220, 65, 20, "Don't", 1),
                _tsv_row(3, 765, 220, 60, 20, "Save", 2),
                _tsv_row(4, 850, 220, 60, 20, "Save", 1),
            ])
            stacked_tsv = "\n".join([
                header,
                _tsv_row(1, 100, 120, 70, 26, "Save", 1),
                _tsv_row(1, 180, 120, 120, 26, "changes?", 2),
                _tsv_row(2, 180, 200, 60, 20, "Save", 1),
                _tsv_row(3, 180, 260, 65, 20, "Don't", 1),
                _tsv_row(3, 255, 260, 60, 20, "Save", 2),
                _tsv_row(4, 180, 320, 80, 20, "Cancel", 1),
            ])
            image = Path(tmp) / "prompt.png"
            image.write_bytes(b"")
            for tsv in (horizontal_tsv, shared_line_tsv):
                out = io.StringIO()
                with mock.patch.object(close_guard.subprocess, "check_output", return_value=tsv):
                    with contextlib.redirect_stdout(out):
                        close_guard.screen("tesseract", image, *close_guard.PROMPT, answer="Cancel")
                self.assertEqual(out.getvalue().strip(), "445 115")
            for bad in (swapped_tsv, stacked_tsv):
                with mock.patch.object(close_guard.subprocess, "check_output", return_value=bad):
                    with self.assertRaises(SystemExit):
                        close_guard.screen("tesseract", image, *close_guard.PROMPT, answer="Cancel")

    def test_window_options_load_json_arg_handles_inline_and_bom_file(self):
        window_checks = _load("window_options_json_arg_checks", "features/window-options/checks.py")
        payload = {"state": "windowed", "client": [0, 0, 900, 600]}
        self.assertEqual(window_checks._load_json_arg(json.dumps(payload)), payload)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.json"
            path.write_bytes(b"\xef\xbb\xbf" + json.dumps(payload).encode("utf-8"))
            self.assertEqual(window_checks._load_json_arg(str(path)), payload)

        ps = (REPO / "features/window-options/windows.ps1").read_text(encoding="utf-8")
        self.assertIn("inherits-active-$mode-first.json", ps)
        self.assertIn("inherits-active-$mode-second.json", ps)
        self.assertIn("inherits-active $homePath $expectedState $firstPath $secondPath $after windows 2>&1", ps)
        self.assertGreaterEqual(ps.count("$ErrorActionPreference = 'Continue'"), 4)

        ws_ps = (REPO / "features/websocket/windows.ps1").read_text(encoding="utf-8")
        self.assertIn("$ErrorActionPreference = 'Continue'", ws_ps)

    def test_tray_isolated_uses_private_runtime_dir(self):
        tray_linux = (REPO / "features/tray/linux.sh").read_text(encoding="utf-8")
        self.assertIn("yard-isolated-tray.XXXXXXXX", tray_linux)
        self.assertIn('export XDG_RUNTIME_DIR="$isolated_dir/runtime"', tray_linux)
        self.assertIn("dbus-update-activation-environment DISPLAY XDG_RUNTIME_DIR", tray_linux)
        self.assertIn("configure_accessibility >/dev/null", tray_linux)


if __name__ == "__main__":
    unittest.main()
