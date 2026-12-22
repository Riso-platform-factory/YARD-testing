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

    def test_linux_cancels_portal_chooser_and_targets_quit(self):
        script = Path(__file__).with_name("linux.sh").read_text()
        self.assertIn("--name '^Open With'", script)
        self.assertIn('key --window "$chooser" --clearmodifiers Escape', script)
        self.assertIn('getactivewindow', script)
        self.assertIn('key --window "$yard_window" --clearmodifiers ctrl+q', script)
        self.assertLess(script.index('trace app-quit'), script.index('wait_until 15 migration_exited'))
        self.assertLess(script.index('wait_until 15 migration_exited'), script.index('return 77'))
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
