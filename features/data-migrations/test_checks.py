"""Exact classification of the Explorer failure observed in runner evidence."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class Checks(unittest.TestCase):
    def test_portal_focus_recovery(self):
        body = '''source "$1"
yard_window=44; fixture=$2
touch "$fixture/chooser"
shot() { echo screenshot; }
timeout() { shift; "$@"; }
xdotool() {
 case "$1" in
  search) if [[ -f "$fixture/chooser" ]]; then echo 33; else return 1; fi ;;
  getactivewindow) echo 44 ;;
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
        self.assertIn("key --window 33 --clearmodifiers Escape", result.stdout)

    def test_linux_cancels_portal_chooser_and_uses_xtest_quit(self):
        script = Path(__file__).with_name("linux.sh").read_text()
        self.assertIn("--name '^Open With'", script)
        self.assertIn('key --window "$chooser" --clearmodifiers Escape', script)
        self.assertIn('getactivewindow', script)
        self.assertIn('xdotool key --clearmodifiers ctrl+q', script)
        self.assertNotIn('key --window "$yard_window"', script)
        self.assertLess(script.index('trace app-quit'), script.index('wait_until 15 migration_exited'))
        self.assertLess(script.index('wait_until 15 migration_exited'), script.index('return 77'))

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
