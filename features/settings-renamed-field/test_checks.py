"""Desktop-free fixtures for the renamed-field runner and its completed report."""
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("renamed_report", ROOT / "report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)
checks = report.checks
FEATURE = json.loads((ROOT / "feature.json").read_text())
DIAGNOSTIC = ("2026-12-20T20:20:20+00:00 WARN  [yard_settings::sections] "
              "section settings_tour field text_size was renamed to size\n")
REGISTER = dict(kind="group-start", id=20, name="settings-register", fields={"section": "settings_tour"})
WARN = dict(kind="line", group=20, level="WARN", message="deprecated settings field",
            fields={"section": "settings_tour", "old": "text_size", "new": "size"})
END = dict(kind="group-end", id=20)
QUIT = dict(kind="run-end")


class RenamedField(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.directory = self.root / "renamed-field"
        self.home = self.directory / "home"
        checks.seed(self.home)
        self.settings = self.home / "config/settings.json"
        self.edited = self.settings.read_bytes().replace(b'"text_size": 20', b'"size": 21')
        logs = self.home / "logs"
        logs.mkdir()
        self.log = logs / "yard.log"
        self.log.write_text(DIAGNOSTIC)
        self.trace = logs / "lifecycle.jsonl"
        self.records(REGISTER, WARN, END, QUIT)

    def records(self, *rows):
        self.trace.write_text("".join(json.dumps(row) + "\n" for row in rows))

    def test_reading_preserves_the_exact_jsonc_seed(self):
        seed = self.settings.read_bytes()
        self.assertEqual(seed, (self.directory / "seed.jsonc").read_bytes())
        self.assertIn(b'    // the size of the card\'s text\n    "text_size": 20,\n    "greeting": "hi"', seed)
        checks.disk(self.home, "before")
        with self.assertRaises(AssertionError):
            checks.seed(self.home)
        for changed in (seed + b"\n", self.edited):
            self.settings.write_bytes(changed)
            with self.assertRaises(AssertionError):
                checks.disk(self.home, "before")

    def test_only_the_key_and_value_change_on_the_same_line(self):
        self.settings.write_bytes(self.edited)
        checks.disk(self.home, "after")
        for bad in (checks.SEED, self.edited.replace(b"21", b"20"),
                    self.edited.replace(b'"size"', b'\n    "size"'),
                    self.edited.replace(b"// the size", b"// size"),
                    self.edited.replace(b'"hi"', b'"bye"'),
                    self.edited.replace(b'"size"', b'"text_size": 20, "size"')):
            self.settings.write_bytes(bad)
            with self.subTest(bad=bad), self.assertRaises(AssertionError):
                checks.disk(self.home, "after")

    def test_native_status_requires_one_current_size(self):
        for phase, current, stale in (("before", "size: 20", "size: 21"),
                                      ("after", "size: 21", "size: 20")):
            checks.view(["enabled: true", current], phase)
            for bad in ([], [stale], [current + "0"], [current, stale], [current, current]):
                with self.subTest(phase=phase, bad=bad), self.assertRaises(AssertionError):
                    checks.view(bad, phase)

    def test_exactly_one_diagnostic_warning_including_rotated_logs(self):
        checks.audit(self.home, finished=False)
        for bad in ("", DIAGNOSTIC * 2, DIAGNOSTIC.replace("WARN", "INFO"),
                    DIAGNOSTIC.replace("to size", "to width")):
            self.log.write_text(bad)
            with self.assertRaisesRegex(AssertionError, "diagnostic"):
                checks.audit(self.home, finished=False)
        self.log.write_text(DIAGNOSTIC)
        self.log.with_suffix(".log.old").write_text(DIAGNOSTIC)
        with self.assertRaisesRegex(AssertionError, "diagnostic"):
            checks.audit(self.home, finished=True)

    def test_trace_warning_must_be_inside_the_right_registration(self):
        checks.audit(self.home, finished=True)
        for rows in ([REGISTER], [REGISTER, dict(WARN, level="INFO")],
                     [REGISTER, dict(WARN, message="other")], [REGISTER, dict(WARN, group=2)],
                     [dict(REGISTER, name="settings-write"), WARN],
                     [dict(REGISTER, fields={"section": "other"}), WARN],
                     [WARN, REGISTER], [REGISTER, END, WARN]):
            self.records(*rows, QUIT)
            with self.subTest(rows=rows), self.assertRaisesRegex(AssertionError, "settings-register"):
                checks.audit(self.home, finished=True)

    def test_private_value_in_either_log_but_not_timestamps_or_group_ids(self):
        self.log.write_text(DIAGNOSTIC + "size=20\ntext_size=200\n")
        checks.audit(self.home, finished=True)
        for payload in ('"text_size": 20', "text_size=20", "field text_size value 20"):
            self.log.write_text(DIAGNOSTIC + payload + "\n")
            with self.assertRaisesRegex(AssertionError, "exposed"):
                checks.audit(self.home, finished=False)
        self.log.write_text(DIAGNOSTIC)
        for leak in (dict(WARN, message="text_size: 20"), dict(WARN, fields={"text_size": 20}),
                     dict(WARN, fields={"old": "text_size", "value": "20"})):
            self.records(REGISTER, WARN, END, leak, QUIT)
            with self.assertRaisesRegex(AssertionError, "exposed"):
                checks.audit(self.home, finished=True)
        self.records(REGISTER, WARN, END, QUIT)
        console = self.directory / "stderr.log"
        console.write_text("   20.000s WARN [settings-register] old=text_size new=size\n")
        checks.audit(self.home, finished=True)
        console.write_text("   0.100s WARN [settings-register] text_size=20\n")
        with self.assertRaisesRegex(AssertionError, "exposed"):
            checks.audit(self.home, finished=True)

    def test_only_a_completed_trace_can_pass_after_quit(self):
        self.settings.write_bytes(self.edited)
        checks.finish(self.home, "linux")
        for tail in ([], [QUIT, END]):
            self.records(REGISTER, WARN, END, *tail)
            checks.audit(self.home, finished=False)
            with self.assertRaisesRegex(AssertionError, "run-end"):
                checks.finish(self.home, "linux")
        self.records(REGISTER, WARN, END, QUIT)
        with self.trace.open("a") as trace:
            trace.write('{"kind":')
        with self.assertRaises(json.JSONDecodeError):
            checks.finish(self.home, "linux")

    def test_windows_exit_and_completed_report(self):
        self.settings.write_bytes(self.edited)
        harness = SimpleNamespace(ROOT=self.root, read_case=lambda name, os_name:
                                  dict(case=name, status="PASS", detail="", evidence=[]))
        code = self.directory / "exit-code.txt"
        self.assertEqual(report.rows(harness, FEATURE, "windows")[0]["status"], "FAIL")
        code.write_bytes(b"0\r\n")
        row, = report.rows(harness, FEATURE, "windows")
        self.assertEqual(row["status"], "PASS")
        self.assertIn("renamed-field/exit-code.txt", row["evidence"])
        for bad in ("1", "-1", ""):
            code.write_text(bad)
            row, = report.rows(harness, FEATURE, "windows")
            self.assertEqual(row["status"], "FAIL")
            self.assertIn("exit code", row["detail"])
        self.records(REGISTER, WARN, END)
        self.assertEqual(report.rows(harness, FEATURE, "linux")[0]["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
