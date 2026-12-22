"""Exact classification of the Explorer failure observed in runner evidence."""
from pathlib import Path
import subprocess
import sys
import unittest


class Checks(unittest.TestCase):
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
