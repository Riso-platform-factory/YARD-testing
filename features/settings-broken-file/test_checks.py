"""Negative evidence tests for the broken-file desktop cases."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch


def load(name):
    spec = importlib.util.spec_from_file_location("broken_" + name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checks = load("checks")
report = load("report")
feature = json.loads(Path(__file__).with_name("feature.json").read_text(encoding="utf-8"))


def node(name, role="push button", **kwargs):
    return dict(name=name, role=role, **kwargs)


search = node("Search settings", "entry")
reset = node("Reset file")
open_file = node("Open file")


class NativeEvidence(unittest.TestCase):
    def test_registration_and_selection(self):
        root = Path(__file__).resolve().parents[2]
        common = ["broken-startup", "broken-runtime", "broken-refused-change",
                  "broken-reset", "broken-reset-unchanged"]
        self.assertEqual(feature["cases"]["windows"], common)
        self.assertEqual(feature["cases"]["linux"], common + ["broken-reset-refused"])
        self.assertEqual(feature["tour"], "SETTINGS_TOUR")
        self.assertTrue(feature["check_trace_errors"])
        for case in feature["cases"]["linux"]:
            self.assertEqual(feature["runner"][case]["value"], "broken")
        workflow = (root / ".github/workflows/runner-tests.yml").read_text()
        default = next(line.split("default: ", 1)[1] for line in workflow.splitlines()
                       if line.strip().startswith("default: "))
        for selection in (default, (root / "features.txt").read_text().strip()):
            self.assertEqual(selection.split(",").count("settings-broken-file"), 1)
        catalog = json.loads((root / "features/tour-tabs/catalog.json").read_text())
        tour = next(t for t in catalog["tours"] if t["variable"] == feature["tour"])
        self.assertIn("broken", tour["cases"])

    def test_toast_before_settings_requires_action_and_exact_location(self):
        for origin, location in (("startup", "1, column 1"), ("runtime", "2, column 8")):
            message = node(f"settings.json has an error at line {location}. Your settings are not applied.", "alert")
            checks.view([message, open_file], "toast-" + origin)
            for missing in ([message], [message, node("Open file", "label")], [open_file]):
                with self.assertRaises(AssertionError):
                    checks.view(missing, "toast-" + origin)
        with self.assertRaises(AssertionError):
            checks.view([message, open_file], "toast-startup")

    def test_callout_accepts_atspi_description_or_uia_static_text(self):
        body = ("Line 2, column 8. Your settings are not applied, and changes made here "
                "are not saved until the file is fixed.")
        tree = node("YARD", "frame", children=[search, node(checks.TITLE, "panel", description=body),
                                               open_file, reset])
        checks.view(tree, "page-runtime")
        rows = [node("Search settings", "ControlType.Edit"), node(checks.TITLE, "ControlType.Group"),
                node("", "ControlType.Text", text=body), node("Open file", "ControlType.Button"),
                node("Reset file", "ControlType.Button")]
        checks.view(rows, "page-runtime")
        for i in range(len(rows)):
            with self.assertRaises(AssertionError):
                checks.view(rows[:i] + rows[i + 1:], "page-runtime")
        with self.assertRaises(AssertionError):
            checks.view(tree, "page-startup")

    def test_cancel_requires_confirmation_text_and_both_actions_to_disappear(self):
        caption = node("", "label", text="The current file is kept as a backup beside it.")
        closed = [search, reset]
        confirm = [caption, node("Confirm reset"), node("Cancel")]
        checks.view(closed + confirm, "confirm")
        checks.view(closed, "cancel")
        for i, remaining in enumerate(confirm):
            with self.assertRaises(AssertionError):
                checks.view(closed + confirm[:i] + confirm[i + 1:], "confirm")
            with self.assertRaises(AssertionError):
                checks.view(closed + [remaining], "cancel")
        caption.update(text="", value=checks.BACKUP)
        with self.assertRaises(AssertionError):
            checks.view(closed + confirm, "confirm")

    def test_repair_outcomes_require_live_settings_and_no_stale_callout(self):
        for phase, message in checks.OUTCOMES.items():
            rows = [search, node(message, "status bar")]
            checks.view(rows, phase)
            with self.assertRaises(AssertionError):
                checks.view(rows[1:], phase)
            with self.assertRaises(AssertionError):
                checks.view([search, node(message[:-1], "status bar")], phase)
            if phase in ("reset", "again", "unchanged"):
                for stale in (reset, node(checks.TITLE, "panel"), node("Line 1, column 1.", "label")):
                    with self.assertRaises(AssertionError):
                        checks.view(rows + [stale], phase)


class CaseFiles(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.home = self.root / "broken-startup/home"
        self.path = self.home / "config/settings.json"
        self.backup = self.path.with_name("settings.json.bak")
        self.logs = self.home / "logs"
        self.logs.mkdir(parents=True)
        self.log = self.logs / "yard.log"
        self.log.write_text("started\n")
        self.trace = self.logs / "lifecycle.jsonl"

    def test_startup_runtime_and_marker(self):
        checks.seed(self.home, "broken-runtime")
        self.assertFalse(self.path.exists())
        checks.seed(self.home, "broken-startup")
        self.assertEqual(self.path.read_bytes(), b"not json")
        self.assertTrue(any(marker.startswith("Runner-") and marker.encode() in checks.SEED
                            for marker in feature["private_markers"]))

    def test_unchanged_replaces_only_after_resolving_button_and_before_click(self):
        checks.seed(self.home, "broken-reset-unchanged")
        events = []

        def click(index):
            events.append((index, self.path.read_bytes()))
            return True

        def find(pid, name, role):
            events.append((pid, name, role, self.path.read_bytes()))
            action = SimpleNamespace(get_n_actions=lambda: 1, do_action=click)
            return {}, SimpleNamespace(get_action_iface=lambda: action)

        with patch.object(checks.runpy, "run_path", return_value={"find_node": find}):
            checks.confirm_after_edit(self.home, 17)
        self.assertEqual(events, [(17, "Confirm reset", "push button", checks.SEED), (0, checks.VALID)])

    def test_preserved_files_and_no_stray_backups(self):
        checks.seed(self.home, "broken-reset-unchanged")
        for phase in ("change", "cancel", "refused", "unchanged"):
            if phase == "unchanged":
                self.path.with_suffix(".valid").replace(self.path)
            checks.disk(self.home, phase, True)
            original = self.path.read_bytes()
            self.path.write_bytes(original + b"\n")
            with self.assertRaises(AssertionError):
                checks.disk(self.home, phase, True)
            self.path.write_bytes(original)
            stray = self.path.with_name("settings.json.bak.9")
            stray.touch()
            with self.assertRaises(AssertionError):
                checks.disk(self.home, phase, True)
            stray.unlink()

    def test_two_distinct_backups_and_linux_modes(self):
        checks.seed(self.home, "broken-reset")
        self.path.rename(self.backup)
        self.path.write_bytes(b"{}")
        self.backup.chmod(0o644)
        checks.disk(self.home, "reset", False)
        with self.assertRaises(AssertionError):
            checks.disk(self.home, "reset", True)
        self.backup.chmod(0o600)
        checks.disk(self.home, "reset", True)
        with self.assertRaises(AssertionError):
            checks.disk(self.home, "again", True)
        second = self.path.with_name("settings.json.bak.2")
        second.write_bytes(b'{\n  "a": ?\n}')
        second.chmod(0o600)
        checks.disk(self.home, "again", True)
        for path in (self.path, self.backup, second):
            original = path.read_bytes()
            path.write_bytes(original + b"\n")
            with self.assertRaises(AssertionError):
                checks.disk(self.home, "again", True)
            path.write_bytes(original)

    def audit(self, case, records):
        self.trace.write_text("".join(json.dumps(row) + "\n" for row in records))
        checks.audit(self.home, case, feature["private_markers"])

    def test_exact_messages_in_two_file_repairs(self):
        records = []
        for group in (1, 2):
            records.append(dict(kind="group-start", id=group, name="settings-repair", fields={"kind": "file"}))
            for message in ("backup written", "written"):
                records.append(dict(kind="line", group=group, level="DEBUG", message=message))
        self.audit("broken-reset", records)
        for bad in (records[:-1], records[:3], [dict(records[0], fields={"kind": "field"})] + records[1:],
                    records + [dict(records[-1], level="ERROR")],
                    records[:-1] + [dict(records[-1], group=1)]):
            with self.assertRaises(AssertionError):
                self.audit("broken-reset", bad)
        self.audit("broken-reset-unchanged", [records[0], dict(records[1], message="unchanged")])
        with self.assertRaises(AssertionError):
            self.audit("broken-reset-unchanged", records[:3])

    def test_refusal_warn_exactly_once_in_each_log(self):
        group = dict(kind="group-start", id=5, name="settings-repair", fields={"kind": "file"})
        warn = dict(kind="line", group=5, level="WARN", message="the settings file could not be reset: WriteFailed")
        line = "2026-01-01 WARN [yard_settings] " + warn["message"] + "\n"
        self.log.write_text(line)
        self.audit("broken-reset-refused", [group, warn])
        for events in ([], [warn, warn], [dict(warn, group=1)], [dict(warn, level="INFO")]):
            with self.assertRaises(AssertionError):
                self.audit("broken-reset-refused", [group, *events])
        self.log.write_text(line * 2)
        with self.assertRaises(AssertionError):
            self.audit("broken-reset-refused", [group, warn])

    def test_home_allowed_only_in_load_and_reload_path(self):
        for group in ("settings-load", "settings-reload"):
            row = dict(kind="group-start", id=1, name=group, fields={"path": str(self.path)})
            self.audit("broken-startup", [row])
            for bad in (dict(row, name="settings-repair"), dict(row, fields={"path": str(self.backup)}),
                        dict(row, fields={"path": str(self.path), "other": str(self.home / "data")}),
                        dict(kind="line", group=1, level="INFO", message="", fields=row["fields"])):
                with self.assertRaises(AssertionError):
                    self.audit("broken-startup", [bad])
        for value in ("settings.json.bak.2", str(self.home / "config"), *feature["private_markers"]):
            with self.assertRaises(AssertionError):
                self.audit("broken-startup", [dict(kind="line", group=8, level="INFO", message=value)])
        with self.assertRaises(AssertionError):
            checks.private(r"leaked C:\\Users\\runner\\HOME\\config", r"c:\users\runner\home", [])

    def test_completed_report_scans_rotated_log_after_pass(self):
        self.audit("broken-startup", [])
        harness = SimpleNamespace(ROOT=self.root, read_case=lambda case, os_name:
                                  dict(case=case, status="PASS", detail="", evidence=[]))
        plan = dict(feature, cases={"linux": ["broken-startup"]})
        self.assertEqual(report.rows(harness, plan, "linux")[0]["status"], "PASS")
        for leak in ("settings.json.bak", str(self.path), "Runner-private-broken-186"):
            (self.logs / "yard.log.old").write_text(leak)
            self.assertEqual(report.rows(harness, plan, "linux")[0]["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
