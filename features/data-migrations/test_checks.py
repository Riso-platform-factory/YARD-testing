"""Exact classification of the Explorer failure observed in runner evidence."""
from pathlib import Path
import subprocess
import re
import sys
import tempfile
import unittest


class Checks(unittest.TestCase):
    def test_portal_focus_recovery(self):
        body = '''source "$1"
yard_window=44; app_pid=100; fixture=$2
touch "$fixture/chooser"
shot() { echo screenshot; }
timeout() { shift; "$@"; }
xdotool() {
 case "$1" in
  search) if [[ -f "$fixture/chooser" ]]; then echo 33; else return 1; fi ;;
  getactivewindow) echo 44 ;;
  getwindowpid) echo 200 ;;
  key) echo "$*"; rm "$fixture/chooser" ;;
 esac
}
if migration_focus_for_quit; then exit 1; fi
migration_focus_for_quit || exit 2
'''
        with tempfile.TemporaryDirectory() as temporary:
            result = subprocess.run(["bash", "-c", body, "test", str(Path(__file__).with_name("linux.sh")), temporary],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("key --clearmodifiers Escape", result.stdout)
        self.assertIn("dismissed by XTEST Escape", result.stdout)

    def test_linux_cancels_portal_chooser_and_uses_xtest_quit(self):
        script = Path(__file__).with_name("linux.sh").read_text()
        self.assertIn("--name '^Open With'", script)
        self.assertIn('key --clearmodifiers Escape', script)
        self.assertIn('getactivewindow', script)
        self.assertIn('xdotool key --clearmodifiers ctrl+q', script)
        self.assertNotIn('key --window "$yard_window"', script)
        self.assertLess(script.index('trace app-quit'), script.index('wait_until 15 migration_exited'))
        self.assertLess(script.index('wait_until 15 migration_exited'), script.index('return 77'))

    def test_every_feature_key_uses_xtest(self):
        root = Path(__file__).resolve().parents[1]
        commands = []
        for feature in ("data-store", "data-migrations"):
            for script in (root / feature).iterdir():
                if script.suffix not in (".sh", ".ps1"):
                    continue
                text = script.read_text(encoding="utf-8-sig").replace("\\\n", " ")
                for command in re.findall(r"\bxdotool\s+key\b[^\n]*", text):
                    commands.append(command)
                    self.assertNotIn("--window", command, str(script.name))
        self.assertGreaterEqual(len(commands), 3)

    def test_chooser_only_close_fallback_and_refusal_guards(self):
        body = '''source "$1"
yard_window=0x2c; app_pid=100; fixture=$2; strategy=$3
touch "$fixture/chooser"
shot() { echo screenshot; }
timeout() { shift; "$@"; }
sleep() { :; }
wait_until() { shift; "$@"; }
xdotool() {
 case "$1" in
  search) if [[ -f "$fixture/chooser" ]]; then
            if [[ $strategy == same-window ]]; then echo 44; else echo 33; fi
          else return 1; fi ;;
  getwindowpid) if [[ $strategy == same-process ]]; then echo 100; else echo 200; fi ;;
  getactivewindow) echo 44 ;;
  windowactivate) echo "activate $3" ;;
  key) echo "$*"; [[ "$*" != *--window* ]] || exit 91 ;;
  windowclose) echo "$*"; [[ $2 == 33 ]] || exit 92
               if [[ $strategy != stuck ]]; then rm "$fixture/chooser"; fi ;;
 esac
}
if migration_focus_for_quit; then exit 1; fi
if [[ $strategy == fallback ]]; then
 migration_focus_for_quit || exit 2
else
 if migration_focus_for_quit; then exit 3; fi
fi
'''
        for strategy in ("fallback", "stuck", "same-window", "same-process"):
            with self.subTest(strategy=strategy), tempfile.TemporaryDirectory() as temporary:
                result = subprocess.run(["bash", "-c", body, "test", str(Path(__file__).with_name("linux.sh")), temporary, strategy],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                if strategy in ("fallback", "stuck"):
                    self.assertEqual(result.stdout.count("screenshot"), 1)
                    self.assertIn("windowclose 33", result.stdout)
                else:
                    self.assertNotIn("windowclose", result.stdout)
                    self.assertNotIn("key --clearmodifiers Escape", result.stdout)
                if strategy == "fallback":
                    self.assertIn("dismissed by chooser-only windowclose", result.stdout)
                    self.assertLess(result.stdout.index("windowclose 33"), result.stdout.index("activate 0x2c"))
                else:
                    self.assertNotIn("activate 0x2c", result.stdout)

    def test_active_window_ids_are_compared_numerically(self):
        body = '''source "$1"
yard_window=$2; reported_id=$3
timeout() { shift; "$@"; }
xdotool() {
 case "$1" in
  search) return 1 ;;
  getactivewindow) echo "$reported_id" ;;
 esac
}
migration_focus_for_quit
'''
        script = str(Path(__file__).with_name("linux.sh"))
        for expected, active, passes in (("0x800001", "8388609", True), ("8388609", "0X800001", True),
                                         ("00044", "0x2c", True), ("44", "44", True),
                                         ("44", "45", False), ("44", "", False),
                                         ("invalid", "44", False), ("0", "0", False)):
            with self.subTest(expected=expected, active=active):
                result = subprocess.run(["bash", "-c", body, "test", script, expected, active],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, passes, result.stderr)

    def test_quit_sequence_emits_xtest_then_requires_trace_and_exit(self):
        body = '''set -e
source "$1"
case_name=migration-inactive; tour_variable=TEST_MIGRATE_TOUR
yard_window=0x800001; python=:; feature_root=fixture; YARD_HOME=fixture
start_app() { true & app_pid=$!; wait "$app_pid"; }
a11y() { :; }; shot() { :; }
wait_until() { shift; "$@"; }
timeout() { shift; "$@"; }
migration_exited() { echo exit-wait; }
trace() { echo "trace $1"; }
xdotool() {
 case "$1" in
  search) return 1 ;;
  getactivewindow) echo 8388609 ;;
  key) [[ "$*" != *--window* ]] || return 90; echo "$*" ;;
 esac
}
migration_case
'''
        result = subprocess.run(["bash", "-c", body, "test", str(Path(__file__).with_name("linux.sh"))],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("key --clearmodifiers ctrl+q", result.stdout)
        self.assertLess(result.stdout.index("key --clearmodifiers ctrl+q"), result.stdout.index("trace app-quit"))
        self.assertLess(result.stdout.index("trace app-quit"), result.stdout.index("exit-wait"))
    def test_only_known_selection_timeout_is_blocked(self):
        known = "Timed out observing Explorer selection of the requested folder (known: YARD#26)"
        for message, code in ((known, 77), (known + " extra", 1),
                              ("Unexpected Explorer failure", 1), ("Timed out closing YARD", 1)):
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("checks.py")),
                                     "reveal-failure", message], capture_output=True, text=True)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertEqual("Known issue YARD#26" in result.stdout, code == 77)

    def test_audit_and_clean_close_precede_blocked_verdict(self):
        script = Path(__file__).with_name("windows.ps1").read_text(encoding="utf-8-sig")
        self.assertLess(script.index("CloseMainWindow()"), script.index("reveal-failure $revealFailure"))
        self.assertLess(script.index("if ($code -ne 0)"), script.index("reveal-failure $revealFailure"))
        self.assertIn("[DesktopInputUnavailableException]::new", script)
        self.assertIn("throw $revealFailure", script)


if __name__ == "__main__":
    unittest.main()
