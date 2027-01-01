"""Fixture tests for log-files-unclean-exit checks and registration."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PIN = "9dc587b9a0213da557ba6e3b44af39177298d389"
spec = importlib.util.spec_from_file_location(
    "unclean_exit_checks", ROOT / "features/log-files-unclean-exit/checks.py"
)
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


def start_line(ts):
    return f"{ts} INFO [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting"


def warn_line(ts, message):
    return f"{ts} WARN [yard_log::diagnostic_log] {message}"


def write_trace(home, last_kind="run-end"):
    logs = home / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    rows = [
        {"kind": "run-start", "t": 0, "name": "yard", "version": "0.1.0",
         "identifier": "vn.risotech.yard", "os": "linux"},
        {"kind": "group-start", "t": 100, "id": 1, "parent": None,
         "name": "app-running", "fields": {}, "thread": "main"},
    ]
    if last_kind == "run-end":
        rows.append({"kind": "run-end", "t": 500})
    elif last_kind == "group-end":
        rows.append({"kind": "group-end", "t": 500, "id": 1, "outcome": "success"})
    (logs / "lifecycle.jsonl").write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8"
    )


class UncleanExitChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "home"
        self.logs = self.home / "logs"
        self.logs.mkdir(parents=True)

    def test_manifest_registration_and_driver_commands(self):
        manifest = json.loads(
            (ROOT / "features/log-files-unclean-exit/feature.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["commit"], PIN)
        self.assertEqual(
            manifest["cases"],
            {"linux": ["log-files-unclean-exit"], "windows": ["log-files-unclean-exit"]},
        )
        self.assertTrue(manifest["check_trace_errors"])
        workflow = (ROOT / ".github/workflows/runner-tests.yml").read_text(encoding="utf-8")
        default = next(
            line.split("default: ", 1)[1]
            for line in workflow.splitlines()
            if line.strip().startswith("default: ")
        )
        for selection in (default, (ROOT / "features.txt").read_text(encoding="utf-8").strip()):
            self.assertEqual(selection.split(",").count("log-files-unclean-exit"), 1)
        linux = (ROOT / "features/log-files-unclean-exit/linux.sh").read_text(encoding="utf-8")
        windows = (ROOT / "features/log-files-unclean-exit/windows.ps1").read_text(encoding="utf-8")
        self.assertIn('kill -KILL "$app_pid"', linux)
        self.assertIn("taskkill /F /PID $killPid", windows)
        for step in ("marker", "launch-b", "after-b", "launch-c"):
            self.assertIn(step, linux)
            self.assertIn(step, windows)

    def test_marker_pass_and_fail(self):
        with self.assertRaisesRegex(AssertionError, "Missing running marker"):
            checks.check_marker(self.home)
        marker = self.logs / "yard.running"
        marker.write_text("version=0.1.0 started=1700000001\n", encoding="utf-8")
        self.assertEqual(
            checks.check_marker(self.home),
            ("0.1.0", 1700000001, "version=0.1.0 started=1700000001"),
        )
        for bad in ("", "version= started=10\n", "version=0.1.0 started=abc\n", "/tmp/path\n"):
            with self.subTest(bad=bad):
                marker.write_text(bad, encoding="utf-8")
                with self.assertRaisesRegex(AssertionError, "Invalid running marker"):
                    checks.check_marker(self.home)

    def test_launch_b_pass_and_fail(self):
        prev = "version=0.1.0 started=1700000001"
        msg = f"the previous run did not end cleanly ({prev})"
        log_b = "\n".join([
            start_line("2026-12-31T00:00:01+00:00"),
            start_line("2026-12-31T00:00:02+00:00"),
            warn_line("2026-12-31T00:00:02+00:00", msg),
        ]) + "\n"
        (self.logs / "yard.log").write_text(log_b, encoding="utf-8")
        (self.logs / "yard.running").write_text("version=0.1.0 started=1700000002\n", encoding="utf-8")
        self.assertEqual(checks.check_launch_b(self.home, prev), "version=0.1.0 started=1700000002")

        # Missing WARN fails.
        (self.logs / "yard.log").write_text(
            "\n".join([
                start_line("2026-12-31T00:00:01+00:00"),
                start_line("2026-12-31T00:00:02+00:00"),
            ]) + "\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(AssertionError, "found 0"):
            checks.check_launch_b(self.home, prev)

        # Duplicate WARN fails.
        (self.logs / "yard.log").write_text(log_b + warn_line("2026-12-31T00:00:03+00:00", msg) + "\n")
        with self.assertRaisesRegex(AssertionError, "found 2"):
            checks.check_launch_b(self.home, prev)

        # Wrong previous marker metadata fails.
        (self.logs / "yard.log").write_text(log_b, encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "Expected launch B WARN"):
            checks.check_launch_b(self.home, "version=0.1.0 started=1700000099")

        # Only one run fails.
        (self.logs / "yard.log").write_text(
            start_line("2026-12-31T00:00:02+00:00") + "\n" + warn_line("2026-12-31T00:00:02+00:00", msg) + "\n"
        )
        with self.assertRaisesRegex(AssertionError, "found 1 run"):
            checks.check_launch_b(self.home, prev)

        # Rotated log (A in yard.log.old, B in yard.log) passes.
        (self.logs / "yard.log.old").write_text(start_line("2026-12-31T00:00:01+00:00") + "\n")
        (self.logs / "yard.log").write_text(
            start_line("2026-12-31T00:00:02+00:00") + "\n" + warn_line("2026-12-31T00:00:02+00:00", msg) + "\n"
        )
        checks.check_launch_b(self.home, prev)

        # Missing new running marker fails.
        (self.logs / "yard.running").unlink()
        with self.assertRaisesRegex(AssertionError, "Missing running marker"):
            checks.check_launch_b(self.home, prev)

        # Running marker with earlier start time fails.
        (self.logs / "yard.running").write_text("version=0.1.0 started=1700000000\n", encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "earlier than launch A"):
            checks.check_launch_b(self.home, prev)

    def test_after_b_pass_and_fail(self):
        write_trace(self.home, last_kind="run-end")
        checks.check_after_b(self.home)

        (self.logs / "yard.running").write_text("version=0.1.0 started=1700000002\n", encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "not removed"):
            checks.check_after_b(self.home)
        (self.logs / "yard.running").unlink()

        write_trace(self.home, last_kind="group-end")
        with self.assertRaisesRegex(AssertionError, "run-end"):
            checks.check_after_b(self.home)

        (self.logs / "lifecycle.jsonl").write_text("{not-json\n", encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "not valid JSON"):
            checks.check_after_b(self.home)

    def test_launch_c_pass_and_fail(self):
        warn = warn_line(
            "2026-12-31T00:00:02+00:00",
            "the previous run did not end cleanly (version=0.1.0 started=1700000001)",
        )
        write_trace(self.home, last_kind="run-end")
        # B's WARN still present in appended yard.log does not fail C when C is clean.
        (self.logs / "yard.log").write_text(
            "\n".join([
                start_line("2026-12-31T00:00:01+00:00"),
                start_line("2026-12-31T00:00:02+00:00"),
                warn,
                start_line("2026-12-31T00:00:05+00:00"),
            ]) + "\n",
            encoding="utf-8",
        )
        checks.check_launch_c(self.home)

        # Rotated log (B in yard.log.old, clean C in yard.log) passes.
        (self.logs / "yard.log.old").write_text(
            start_line("2026-12-31T00:00:02+00:00") + "\n" + warn + "\n", encoding="utf-8"
        )
        (self.logs / "yard.log").write_text(start_line("2026-12-31T00:00:05+00:00") + "\n", encoding="utf-8")
        checks.check_launch_c(self.home)

        # WARN in C's run fails.
        (self.logs / "yard.log").write_text(
            start_line("2026-12-31T00:00:05+00:00") + "\n"
            + warn_line("2026-12-31T00:00:05+00:00", "the previous run did not end cleanly") + "\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(AssertionError, "Unexpected unclean-exit WARN in launch C"):
            checks.check_launch_c(self.home)

        # Leftover running marker after C fails.
        (self.logs / "yard.log").write_text(start_line("2026-12-31T00:00:05+00:00") + "\n", encoding="utf-8")
        (self.logs / "yard.running").write_text("version=0.1.0 started=1700000005\n", encoding="utf-8")
        with self.assertRaisesRegex(AssertionError, "not removed"):
            checks.check_launch_c(self.home)
        (self.logs / "yard.running").unlink()

        # Trace without run-end fails.
        write_trace(self.home, last_kind="group-end")
        with self.assertRaisesRegex(AssertionError, "run-end"):
            checks.check_launch_c(self.home)


if __name__ == "__main__":
    unittest.main()
