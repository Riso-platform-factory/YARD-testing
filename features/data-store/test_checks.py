"""Regressions for connection failures, recovery evidence and log privacy."""

from contextlib import closing, redirect_stdout
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import shutil
import subprocess
import tempfile
import struct
import zlib
import unittest
from unittest.mock import patch

os.environ.setdefault("RESULTS", "results")
spec = importlib.util.spec_from_file_location("data_checks", Path(__file__).with_name("checks.py"))
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class Checks(unittest.TestCase):
    def test_16_bit_note_reread_and_capture_channel_formats(self):
        fixture = c.HERE / "fixtures"
        reader = c.crop_png_reader()
        self.assertEqual(reader(fixture / "note-1-16.png"), reader(fixture / "note-1.png"))
        image = self.directory / "state.png"
        shutil.copyfile(fixture / "note-1-16.png", image)
        tsv = (fixture / "note-1-misread.tsv").read_text()
        with patch.object(c.subprocess, "check_output", side_effect=[tsv, "Note 1 (not done)"]), redirect_stdout(io.StringIO()):
            c.screen("ocr", image, "Note 1 (not done)")
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        for depth, kind, channels in ((8, 6, 4), (16, 6, 4), (16, 2, 3), (16, 0, 1), (16, 4, 2)):
            values = bytes(range(20, 20 + channels))
            raw = values if depth == 8 else b"".join(bytes((v, v)) for v in values)
            image.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, depth, kind, 0, 0, 0))
                              + chunk(b"IDAT", zlib.compress(b"\0" + raw)) + chunk(b"IEND", b""))
            self.assertEqual(reader(image), (1, 1, channels, [bytearray(values)]))

    def test_logical_snapshot_ignores_checkpoint_but_detects_content_changes(self):
        dbfile = self.home / c.DB
        dbfile.parent.mkdir(parents=True)
        db = sqlite3.connect(dbfile)
        self.addCleanup(db.close)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA wal_autocheckpoint=0")
        db.execute('CREATE TABLE "yard.migrations" (extension TEXT, step INTEGER, sql TEXT)')
        db.execute('INSERT INTO "yard.migrations" VALUES (?,?,?)', ("fixture", 1, "CREATE TABLE fixture"))
        db.execute('CREATE TABLE "quoted.table" (id INTEGER PRIMARY KEY, value BLOB)')
        db.execute('INSERT INTO "quoted.table" VALUES (1, ?)', (b"example",))
        db.commit()
        before = c.logical_snapshot(self.home)
        original_bytes = dbfile.read_bytes()
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.assertNotEqual(original_bytes, dbfile.read_bytes())
        self.assertEqual(before, c.logical_snapshot(self.home))
        db.execute('UPDATE "quoted.table" SET value = X\'AB\''); db.commit()
        self.assertNotEqual(before, c.logical_snapshot(self.home))
        db.execute('UPDATE "quoted.table" SET value=?', (b"example",)); db.commit()
        for statement, undo in (("PRAGMA user_version=4", "PRAGMA user_version=0"),
                                ('UPDATE "yard.migrations" SET step=2', 'UPDATE "yard.migrations" SET step=1'),
                                ('CREATE INDEX "fixture-index" ON "quoted.table" (value)', 'DROP INDEX "fixture-index"')):
            db.execute(statement); db.commit()
            self.assertNotEqual(before, c.logical_snapshot(self.home))
            db.execute(undo); db.commit()
            self.assertEqual(before, c.logical_snapshot(self.home))

    def test_privacy_patterns_never_join_physical_lines(self):
        for text in ("requesting an update to the oldest unfinished note\n  10.444s request finished",
                     "CREATE\nTABLE", "CREATE\r\nTABLE", "note\r\n 12"):
            self.assertIsNone(c.privacy_leak(text, ()))
            self.assertIsNone(c.privacy_leak(json.dumps({"message": text}), ()))
        for text in ("Note 1", "note 12", "INSERT private", "CREATE TABLE private", "CREATE\tTABLE"):
            self.assertEqual(c.privacy_leak(text, ()), "SQL or note text")
            self.assertEqual(c.privacy_leak(json.dumps({"message": text}), ()), "SQL or note text")
        self.assertEqual(c.privacy_leak('{"message":"Note\\u00201"}', ()), "SQL or note text")

    def test_observed_double_one_requires_pixel_reread_and_exact_number(self):
        fixture = c.HERE / "fixtures"
        image = self.directory / "state.png"
        shutil.copyfile(fixture / "note-1.png", image)
        tsv = (fixture / "note-1-misread.tsv").read_text()
        for number, passes in ((1, True), (2, False), (3, False), (11, False)):
            with patch.object(c.subprocess, "check_output", side_effect=[tsv, "Note 1 (not done)\n"]) as read:
                with redirect_stdout(io.StringIO()):
                    if passes:
                        c.screen("ocr", image, f"Note {number} (not done)")
                    else:
                        with self.assertRaises(SystemExit):
                            c.screen("ocr", image, f"Note {number} (not done)")
                self.assertIn("7", read.call_args.args[0])
                self.assertTrue((self.directory / "state-note-0.png").is_file())
        # A real second read of Note 11 cannot satisfy Note 1 either.
        with patch.object(c.subprocess, "check_output", side_effect=[tsv, "Note 11 (not done)"]), redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                c.screen("ocr", image, "Note 1 (not done)")

    @unittest.skipUnless(shutil.which("tesseract"), "Tesseract is not on PATH")
    def test_real_single_line_ocr_of_observed_note_pixels(self):
        fixture = c.HERE / "fixtures"
        image = self.directory / "state.png"
        shutil.copyfile(fixture / "note-1.png", image)
        tsv = (fixture / "note-1-misread.tsv").read_text()
        run = c.subprocess.check_output
        def read(args, **kwargs):
            return tsv if "11" in args else run(args, **kwargs)
        with patch.object(c.subprocess, "check_output", side_effect=read), redirect_stdout(io.StringIO()):
            c.screen(shutil.which("tesseract"), image, "Note 1 (not done)")
            with self.assertRaises(SystemExit):
                c.screen(shutil.which("tesseract"), image, "Note 2 (not done)")

    def test_note_evidence_requires_drawing_and_native_presence_avoids_known_issue(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(c.note_result(False, True), c.KNOWN_NOTES)
            self.assertIsNone(c.note_result(True, True))
            for native in (False, True):
                with self.assertRaises(SystemExit):
                    c.note_result(native, False)
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(c.known_notes_result(self.directory), 0)
        self.assertNotIn("Known issue", output.getvalue())
        self.assertFalse((self.directory / "notes-verified.json").exists())
        with redirect_stdout(io.StringIO()):
            c.main("record-note", str(self.directory), "missing", "drawn")
            self.assertEqual(c.known_notes_result(self.directory), 77)
        self.assertTrue((self.directory / "notes-verified.json").is_file())

    def test_prerequisites_accept_only_pass_or_completed_known_210(self):
        result = self.directory / "result.txt"
        result.write_text("PASS\nAll checks passed")
        self.assertTrue(c.prerequisite_ok(self.directory))
        result.write_text("BLOCKED\n" + c.KNOWN_NOTES)
        self.assertFalse(c.prerequisite_ok(self.directory))
        (self.directory / "notes-verified.json").write_text(json.dumps({"issue": 210, "complete": True}))
        self.assertTrue(c.prerequisite_ok(self.directory))
        self.assertEqual(c.main("prerequisite", str(self.directory)), 0)
        for status, detail in (("FAIL", c.KNOWN_NOTES), ("BLOCKED", "runner unavailable"),
                               ("BLOCKED", c.KNOWN_NOTES + "\nOther failure"),
                               ("BLOCKED", "Known issue YARD#26\n" + c.KNOWN_NOTES)):
            result.write_text(status + "\n" + detail)
            self.assertFalse(c.prerequisite_ok(self.directory))

    def test_action_screenshot_follows_completion_and_validated_state(self):
        linux = (c.HERE / "linux.sh").read_text()
        click = linux.split("data_click()", 1)[1].split("data_exited()", 1)[0]
        self.assertLess(click.index('a11y invoke'), click.index('trace "data-tour-$action"'))
        self.assertNotIn('import -window', click)
        screen = linux.split("data_screen()", 1)[1].split("data_click()", 1)[0]
        self.assertLess(screen.index("wait_until 12 data_capture"), screen.index('cp "$case_dir/$name.png"'))
        windows = (c.HERE / "windows.ps1").read_text()
        self.assertIn('Trace "data-tour-$action"', windows)
        self.assertIn("Invoke-DataCheck prerequisite", windows.replace("& python $dataChecks prerequisite", "Invoke-DataCheck prerequisite"))

    def test_shell_paths_are_allowed_but_database_paths_are_not(self):
        home = "isolated-home"
        shell = [dict(kind="group-start", id=1, name="instance-check", fields={"socket": home + "/data/instance/instance.sock"}),
                 dict(kind="group-start", id=2, name="settings-load", fields={"path": home + "/config/settings.json"})]
        text = "\n".join(json.dumps(row) for row in shell)
        self.assertIsNone(c.privacy_leak(text, (home,)))
        for name in ("data-open", "data-migrate", "data-request"):
            scoped = dict(kind="group-start", id=3, name=name, fields={"file": home + "/data/data.sqlite"})
            self.assertEqual(c.privacy_leak(text + "\n" + json.dumps(scoped), (home,)), "a home folder path")
            scoped["fields"] = {}
            child = dict(kind="group-start", id=4, parent=3, name="child", fields={})
            event = dict(kind="line", group=4, target="other", fields={"file": home + "/data/data.sqlite"})
            self.assertEqual(c.privacy_leak("\n".join(json.dumps(r) for r in (scoped, child, event)), (home,)), "a home folder path")
        for line in ('[yard_data::database] could not use database ' + home + '/data/data.sqlite',
                     '0.1s [data-open file=' + home + '/data/data.sqlite] opened'):
            self.assertEqual(c.privacy_leak(line, (home,)), "a home folder path")
        shell[0]["fields"]["secret"] = "SELECT private"
        self.assertEqual(c.privacy_leak(json.dumps(shell[0]), (home,)), "SQL or note text")

    def test_native_labels_buttons_and_note_only_ocr(self):
        script = '''source "$1"
app_pid=11; other_pid=22; yard_window=200; case_dir=fixture
xdotool() { if [[ $1 == getwindowpid ]]; then echo 22; fi; }
timeout() { shift; "$@"; }
import() { :; }
data_check() { if [[ $1 == request-count ]]; then echo 0; fi; }
trace() { :; }
a11y() { printf '%s %s %s %s\\n' "$@"; [[ $2 != missing ]]; }
data_capture initial 'Database actions' ok '!Note 1 (not done)' || exit 1
data_click add 'Add note' || exit 2
if data_capture missing missing; then exit 3; fi
'''
        result = subprocess.run(["bash", "-c", script, "test", str(c.HERE / "linux.sh")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("name Database actions --pid 22", result.stdout)
        self.assertIn("invoke Add note --pid 22", result.stdout)
        windows = (c.HERE / "windows.ps1").read_text()
        self.assertIn("Invoke-DataCheck screen", windows)
        self.assertIn("Find-YardButton $window $Label", windows)
        self.assertIn("$invoke.Invoke()", windows)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name) / "case"
        self.home = self.directory / "home"
        self.logs = self.home / "logs"
        self.logs.mkdir(parents=True)

    def evidence(self, case="corrupt-file"):
        self.case = case
        self.rows = []
        self.next_id = 0

        def group(name, fields=None, stamp=0):
            self.next_id += 1
            self.rows.append(dict(kind="group-start", id=self.next_id, name=name,
                                  fields=fields or {}, t=stamp))
            return self.next_id

        def event(parent, message, level="DEBUG", fields=None, target=c.DATABASE_TARGET):
            self.rows.append(dict(kind="line", group=parent, level=level, target=target,
                                  message=message, fields=fields or {}, t=2_000_000))

        running = group("app-running")
        group("data-open", {"file": "data.sqlite"})
        event(running, "could not use database data.sqlite", "ERROR")
        event(running, "could not use database", "ERROR")
        event(group("data-tour-load"), "request finished", fields={"ok": False}, target="data_tour")
        if case == "corrupt-file":
            for _ in range(2):
                event(group("data-tour-add"), "request finished", fields={"ok": False}, target="data_tour")
            for _ in range(3):
                event(running, "request refused because the database is unavailable", "INFO")
        else:
            opened = group("data-open", {"file": "data.sqlite"}, 1_100_000)
            event(opened, "opened database", fields={"journal_mode": "wal"})
            group("data-migrate", {"extension": "data_tour", "from": 0, "to": 2})
            event(group("data-tour-add"), "request finished", fields={"ok": True}, target="data_tour")
            (self.home / c.DB).parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.home / c.DB)) as db:
                db.execute('CREATE TABLE "data_tour.notes" (id INTEGER, text TEXT, done INTEGER)')
                db.execute('INSERT INTO "data_tour.notes" VALUES (1, ?, 0)', ("Note 1",))
                db.commit()
        group("app-quit")
        self.rows.append(dict(kind="run-end", t=3_000_000))
        prefix = "2026-12-22T00:00:00+00:00 "
        self.diagnostic = (prefix + "INFO [yard_log::diagnostic_log] yard starting\n" + prefix
                           + "ERROR [" + c.DATABASE_TARGET + "] could not use database data.sqlite\n")
        self.write()

    def write(self):
        (self.logs / "yard.log").write_text(self.diagnostic, encoding="utf-8")
        (self.logs / "lifecycle.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in self.rows), encoding="utf-8")
        (self.directory / "stderr.log").write_text("0.1s run-end\n", encoding="utf-8")

    def verify(self):
        self.write()
        with redirect_stdout(io.StringIO()):
            c.verify(self.home, self.case, self.directory, "single")

    def test_basename_failure_is_accepted_in_both_manifests(self):
        self.assertEqual(c.DATABASE_TARGET, "yard_data::database")
        for system in ("linux", "windows"):
            rules = c.FEATURE["expected_errors"][system]["corrupt-file"]
            self.assertEqual(rules, [dict(target=c.DATABASE_TARGET,
                                         message="could not use database data.sqlite")])
            for bad in ("could not use database folder/data.sqlite", "could not use database other.sqlite",
                        "could not open folder/data.sqlite: file is not a database"):
                self.assertFalse(c.matches_diagnostic(rules[0], c.DATABASE_TARGET, bad))
            self.assertFalse(c.matches_diagnostic(rules[0], "other::database", rules[0]["message"]))
        self.evidence()
        self.verify()

    def test_first_failure_is_once_per_exercised_writer_in_each_log(self):
        for stream in ("diagnostic", "lifecycle"):
            for count in (0, 2):
                with self.subTest(stream=stream, count=count):
                    self.evidence()
                    if stream == "diagnostic":
                        lines = self.diagnostic.splitlines(keepends=True)
                        self.diagnostic = lines[0] + lines[1] * count
                    else:
                        error = next(row for row in self.rows if row.get("level") == "ERROR")
                        self.rows.remove(error)
                        self.rows[2:2] = [copy.deepcopy(error) for _ in range(count)]
                    with self.assertRaises(SystemExit):
                        self.verify()

    def test_corruption_is_not_retried_or_silently_untraced(self):
        for mutation in ("retry", "missing-add", "successful-add", "missing-refusal"):
            with self.subTest(mutation=mutation):
                self.evidence()
                if mutation == "retry":
                    self.rows.insert(-1, dict(kind="group-start", id=80, name="data-open",
                                              fields={"file": "data.sqlite"}, t=1_100_000))
                elif mutation in ("missing-add", "successful-add"):
                    add = next(row for row in self.rows if row.get("target") == "data_tour"
                               and row.get("group") == 4)
                    if mutation == "missing-add":
                        self.rows.remove(add)
                    else:
                        add["fields"]["ok"] = True
                else:
                    self.rows.remove(next(row for row in self.rows
                                          if row.get("level") == "INFO"))
                with self.assertRaises(SystemExit):
                    self.verify()

    def test_unknown_errors_and_warnings_still_fail(self):
        for level in ("WARN", "ERROR"):
            for stream in ("diagnostic", "lifecycle"):
                with self.subTest(level=level, stream=stream):
                    self.evidence()
                    if stream == "diagnostic":
                        self.diagnostic += f"2026-12-22T00:00:01+00:00 {level} [yard_data] unexpected\n"
                    else:
                        self.rows.insert(-1, dict(kind="line", group=1, level=level,
                                                  target="yard_data", message="unexpected", fields={}))
                    with self.assertRaises(SystemExit):
                        self.verify()

    def test_known_runner_warning_remains_accepted(self):
        self.evidence()
        message = ("Could not hand the clipboard contents over to the clipboard manager. "
                   "The request timed out.")
        self.diagnostic += ("2026-12-22T00:00:01+00:00 WARN "
                            "[gpui_linux::linux::x11::clipboard] " + message + "\n")
        self.rows.insert(-1, dict(kind="line", group=1, level="WARN", fields={},
                                  target="gpui_linux::linux::x11::clipboard", message=message))
        self.verify()

    def test_data_open_never_exposes_a_folder(self):
        self.evidence()
        self.rows[1]["fields"]["file"] = "folder/data.sqlite"
        with self.assertRaises(SystemExit):
            self.verify()

    def test_home_paths_and_sql_are_private_in_both_logs_and_stderr(self):
        for log in ("yard.log", "lifecycle.jsonl", "stderr.log"):
            for leak in (str(self.home), "SELECT secret", "Note 123"):
                with self.subTest(log=log, leak_kind="home" if leak == str(self.home) else "content"):
                    self.evidence()
                    path = self.directory / log if log == "stderr.log" else self.logs / log
                    path.write_text(path.read_text() + "\n[yard_data::database] " + leak, encoding="utf-8")
                    with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                        c.verify_privacy(self.home, self.directory)

    def test_windows_path_escaping_and_slashes_do_not_hide_a_leak(self):
        # Portable fixture paths, not a runner account or machine folder.
        home = "isolated-home\\hồ sơ"
        for value in (home, home.replace("\\", "/"), home.upper()):
            text = json.dumps({"kind": "line", "target": c.DATABASE_TARGET, "file": value})
            with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                c.verify_private_text(text, (home,))
        with redirect_stdout(io.StringIO()):
            c.verify_private_text("could not use database data.sqlite", (home,))

    def test_recovery_requires_successful_open_migrations_add_and_rows(self):
        self.evidence("unreadable-recovery")
        self.verify()
        original = copy.deepcopy(self.rows)
        for name in ("data-open", "data-migrate", "data-tour-add"):
            with self.subTest(missing=name):
                self.rows = copy.deepcopy(original)
                group = next(row for row in reversed(self.rows) if row.get("name") == name)
                self.rows = [row for row in self.rows if row is not group and row.get("group") != group["id"]]
                with self.assertRaises(SystemExit):
                    self.verify()
        self.rows = original
        with closing(sqlite3.connect(self.home / c.DB)) as db:
            db.execute('DELETE FROM "data_tour.notes"')
            db.commit()
        with self.assertRaises(SystemExit):
            self.verify()

    def test_recovery_requires_one_second_between_open_attempts(self):
        self.evidence("unreadable-recovery")
        opened = [row for row in self.rows if row.get("name") == "data-open"]
        opened[1]["t"] = 999_999
        with self.assertRaises(SystemExit):
            self.verify()

    def test_permission_fixture_is_valid_and_has_no_tour_tables(self):
        c.prepare(self.home, "unreadable-recovery")
        with closing(sqlite3.connect(self.home / c.DB)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("SELECT name FROM sqlite_schema").fetchall(), [])
        # A readable fixture cannot count as unavailable/recovered.
        with self.assertRaises(SystemExit) as error, redirect_stdout(io.StringIO()), patch("sys.stderr", io.StringIO()):
            c.unreadable(self.home)
        self.assertEqual(error.exception.code, 77)
        with patch.object(Path, "open", side_effect=PermissionError), redirect_stdout(io.StringIO()):
            c.unreadable(self.home)
        if os.name == "posix" and os.geteuid() != 0:
            fixture = self.home / c.DB
            try:
                fixture.chmod(0)
                with redirect_stdout(io.StringIO()):
                    c.unreadable(self.home)
            finally:
                fixture.chmod(0o600)

    def test_platform_case_lists_and_permission_cleanup(self):
        self.assertIn("unreadable-recovery", c.CASES["linux"])
        self.assertNotIn("unreadable-recovery", c.CASES["windows"])
        for system in ("linux", "windows"):
            self.assertEqual(c.FEATURE["cases"][system][-1], "no-sql-in-logs")
            self.assertEqual(c.FEATURE["issues"][system], 0)
        linux = (c.HERE / "linux.sh").read_text()
        windows = (c.HERE / "windows.ps1").read_text()
        self.assertIn("trap 'cleanup_case; chmod u+rw", linux)
        self.assertIn('data_check unreadable "$home"', linux)
        self.assertIn('data_quit "$app_pid" "$yard_window"', linux)
        self.assertIn("Stop-DataYard $script:app", windows)
        for script in (linux, windows):
            self.assertIn("--minimum 2", script)
            self.assertNotIn("--count", script)
            self.assertIn("'Database actions'", script)
            self.assertNotIn("'Data tour'", script)

    def test_final_privacy_scan_uses_selected_platform_and_archived_home(self):
        root = self.directory
        self.evidence()
        # The aggregated Windows case must not require Linux-only evidence.
        with patch.object(c, "CASES", {"windows": ["case"], "linux": ["unreadable-recovery"]}):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(c.private_logs(root.parent, "windows"), 0)
            log = self.logs / "yard.log"
            shared = root.parent / "data-store-shared/home"
            log.write_text(log.read_text() + "\n[yard_data::database] " + str(shared.resolve()), encoding="utf-8")
            with self.assertRaises(SystemExit):
                c.private_logs(root.parent, "windows")


if __name__ == "__main__":
    unittest.main()
