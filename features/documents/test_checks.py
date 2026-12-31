"""Unit tests for documents watch-folder and drafts checks."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("documents_checks", ROOT / "features/documents/checks.py")
checks = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checks)


def start_line(ts):
    return f"{ts} INFO [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting"


def write_jsonl(path, records):
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


class DocumentsChecksTests(unittest.TestCase):
    def test_draft_editor_is_selected_all_before_typing_on_both_systems(self):
        root = Path(__file__).resolve().parent
        linux = (root / 'linux.sh').read_text()
        windows = (root / 'windows.ps1').read_text()
        self.assertIn('xdotool key --clearmodifiers ctrl+a\n    timeout 5s xdotool type --clearmodifiers -- "$sentinel"', linux)
        self.assertIn("[Windows.Forms.SendKeys]::SendWait('^a')\n    [Windows.Forms.SendKeys]::SendWait($sentinel)", windows)

    def test_manifest_includes_watch_folder_and_drafts(self):
        manifest = json.loads((ROOT / "features/documents/feature.json").read_text(encoding="utf-8"))
        for os_name in ("linux", "windows"):
            self.assertIn("documents-watch-folder", manifest["cases"][os_name])
            self.assertIn("documents-drafts", manifest["cases"][os_name])
        self.assertIn("document-draft", manifest["privacy_groups"])

    def test_drafts_phases_and_privacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            logs = home / "logs"
            logs.mkdir()
            (logs / "yard.log").write_text(start_line("2026-12-31T00:00:00+00:00") + "\n", encoding="utf-8")
            write_jsonl(logs / "lifecycle.jsonl", [
                {"kind": "group-start", "id": 1, "name": "document-draft-write", "fields": {"extension": "documents_tour"}},
                {"kind": "line", "group": 1, "level": "DEBUG", "message": "fields recorded", "fields": {"bytes": 40}},
            ])
            checks.check_drafts_phase("after-a", home)

            # Leak fails privacy.
            (logs / "yard.log").write_text(start_line("2026-12-31T00:00:00+00:00") + "\n" + checks.SENTINEL + "\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                checks.check_drafts_phase("after-a", home)

            # Launch B: unclean-exit WARN + recover count=1 + delete count=1.
            (logs / "yard.log.old").write_text(start_line("2026-12-31T00:00:00+00:00") + "\n", encoding="utf-8")
            (logs / "yard.log").write_text(
                start_line("2026-12-31T00:00:10+00:00") + "\n"
                "2026-12-31T00:00:10+00:00 WARN [yard_log::diagnostic_log] "
                "the previous run did not end cleanly (version=0.1.0 started=1)\n",
                encoding="utf-8",
            )
            write_jsonl(logs / "lifecycle.jsonl", [
                {"kind": "group-start", "id": 2, "name": "document-drafts-recover", "fields": {"extension": "documents_tour"}},
                {"kind": "line", "group": 2, "level": "DEBUG", "message": "fields recorded", "fields": {"count": 1}},
                {"kind": "group-start", "id": 3, "name": "document-draft-delete", "fields": {"extension": "documents_tour"}},
                {"kind": "line", "group": 3, "level": "DEBUG", "message": "draft deleted", "fields": {"count": 1}},
            ])
            checks.check_drafts_phase("after-b-start", home)
            checks.check_drafts_phase("after-b-discard", home)

            # Launch C: clean exit, recover count=0, no unclean-exit WARN.
            (logs / "yard.log.old").write_text(start_line("2026-12-31T00:00:10+00:00") + "\n", encoding="utf-8")
            (logs / "yard.log").write_text(start_line("2026-12-31T00:00:20+00:00") + "\n", encoding="utf-8")
            write_jsonl(logs / "lifecycle.jsonl", [
                {"kind": "group-start", "id": 4, "name": "document-drafts-recover", "fields": {"extension": "documents_tour"}},
                {"kind": "line", "group": 4, "level": "DEBUG", "message": "fields recorded", "fields": {"count": 0}},
            ])
            checks.check_drafts_phase("after-c", home)

            # Unexpected unclean-exit WARN in launch C fails.
            (logs / "yard.log").write_text(
                start_line("2026-12-31T00:00:20+00:00") + "\n"
                "2026-12-31T00:00:20+00:00 WARN [yard_log::diagnostic_log] "
                "the previous run did not end cleanly (version=0.1.0 started=2)\n",
                encoding="utf-8",
            )
            with self.assertRaises(AssertionError):
                checks.check_drafts_phase("after-c", home)

    def test_watch_folder_check_reads_rotated_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            logs = home / "logs"
            logs.mkdir()
            (logs / "yard.log").write_text(start_line("2026-12-31T00:00:00+00:00") + "\n", encoding="utf-8")
            write_jsonl(logs / "lifecycle.old.jsonl", [
                {"kind": "group-start", "id": 1, "name": "file-watch", "fields": {"extension": "documents_tour", "polling": False}},
                {"kind": "line", "group": 1, "level": "TRACE", "message": "batch", "fields": {"changed": 1}},
            ])
            write_jsonl(logs / "lifecycle.jsonl", [
                {"kind": "cut", "t": 1, "file": "lifecycle.old.jsonl"},
            ])
            checks.check_watch_folder(home)

            # Path leak fails.
            (logs / "yard.log").write_text("watched.note\n", encoding="utf-8")
            with self.assertRaises(AssertionError):
                checks.check_watch_folder(home)


if __name__ == "__main__":
    unittest.main()
