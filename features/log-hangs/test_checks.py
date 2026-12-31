"""Unit tests for log-hangs warning, clipboard, summary, and privacy checks."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("log_hangs_checks", ROOT / "features/log-hangs/checks.py")
checks = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checks)


class LogHangsTests(unittest.TestCase):
    def test_hang_warn_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            logs = home / "logs"
            logs.mkdir()
            log = logs / "yard.log"
            log.write_text(
                "2026-12-31T00:00:00+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n"
                "2026-12-31T00:00:06+00:00 WARN  [yard_log::diagnostic_log::hangs] "
                "hang trigger=threshold phase=steady stall_ms=6120 contributors=[log_tour/src/hangs.rs:34]\n"
                "2026-12-31T00:00:09+00:00 INFO  [yard_log::diagnostic_log::hangs] "
                "hang summary threshold=1 late_frame=0 blocking_work=0 suppressed=0\n",
                encoding="utf-8",
            )
            checks.check_hang_warn(home)
            checks.check_hang_summary(home)

            # Reject stall below 5000 ms.
            log.write_text(
                "2026-12-31T00:00:06+00:00 WARN  [yard_log::diagnostic_log::hangs] "
                "hang trigger=threshold phase=steady stall_ms=4999 contributors=[log_tour/src/hangs.rs:34]\n",
                encoding="utf-8",
            )
            with self.assertRaises(AssertionError):
                checks.check_hang_warn(home)

            # Reject missing log_tour/src/ contributor.
            log.write_text(
                "2026-12-31T00:00:06+00:00 WARN  [yard_log::diagnostic_log::hangs] "
                "hang trigger=threshold phase=steady stall_ms=6000 contributors=[other/src/lib.rs:1]\n",
                encoding="utf-8",
            )
            with self.assertRaises(AssertionError):
                checks.check_hang_warn(home)

            # Reject absolute paths.
            log.write_text(
                "2026-12-31T00:00:06+00:00 WARN  [yard_log::diagnostic_log::hangs] "
                "hang trigger=threshold phase=steady stall_ms=6000 contributors=[/Users/alice/log_tour/src/hangs.rs:34]\n",
                encoding="utf-8",
            )
            with self.assertRaises(AssertionError):
                checks.check_hang_warn(home)

            log.write_text(
                "2026-12-31T00:00:06+00:00 WARN  [yard_log::diagnostic_log::hangs] "
                r"hang trigger=threshold phase=steady stall_ms=6000 contributors=[D:\a\yard\log_tour/src/hangs.rs:34]" + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(AssertionError):
                checks.check_hang_warn(home)

    def test_frame_timing_clipboard(self):
        checks.check_frame_timing_clipboard("Frame timing\nDraw: no frames measured yet\n")
        with self.assertRaises(AssertionError):
            checks.check_frame_timing_clipboard("something else")

    def test_trace_groups_across_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            logs = home / "logs"
            logs.mkdir()
            (logs / "lifecycle.old.jsonl").write_text(
                json.dumps({"kind": "group-start", "id": 1, "name": "hang-monitor", "fields": {}}) + "\n"
                + json.dumps({"kind": "group-start", "id": 2, "name": "log-tour-hang", "fields": {}}) + "\n",
                encoding="utf-8",
            )
            (logs / "lifecycle.jsonl").write_text(
                json.dumps({"kind": "cut", "t": 1, "file": "lifecycle.old.jsonl"}) + "\n"
                + json.dumps({"kind": "group-start", "id": 3, "name": "copy-frame-timing", "fields": {"gpu": True}}) + "\n",
                encoding="utf-8",
            )
            checks.check_trace(home)


if __name__ == "__main__":
    unittest.main()
