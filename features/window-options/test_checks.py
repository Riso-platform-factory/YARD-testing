import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('session_checks', ROOT / 'checks.py')
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


class SessionBounds(unittest.TestCase):
    def test_inactive_bounds_preserved_active_bounds_saved_through_quit(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder); (home / 'data').mkdir()
            expected = home / 'expected.json'
            def write(first=(1000,700), second=(900,650)):
                (home / 'data/session.json').write_text(json.dumps({'windows': [
                    {'bounds': dict(width=w,height=h)} for w,h in (first,second)]}))
            write(); checks.check('baseline',home,expected)
            checks.check('inactive',home,expected)
            with self.assertRaises(AssertionError): checks.check('active',home,expected)
            write(first=(780,560))
            with self.assertRaises(AssertionError): checks.check('inactive',home,expected)
            write(second=(1040,740)); checks.check('active',home,expected)
            checks.check('final',home,expected)
            write(second=(900,650))
            with self.assertRaises(AssertionError): checks.check('final',home,expected)

    def test_native_resize_and_normal_quit_are_driven_on_both_platforms(self):
        linux = (ROOT/'linux.sh').read_text()
        windows = (ROOT/'windows.ps1').read_text()
        for marker in ('windowactivate --sync "$second"', 'windowsize --sync "$first" 780 560',
                       'getactivewindow', 'session-inactive-crop.png', 'ctrl+q', 'session_check final'):
            self.assertIn(marker,linux)
        for marker in ('MoveWindow($first,30,40,780,560', 'GetForegroundWindow() -ne $second',
                       "SendWait('^q')", 'Test-SessionBounds final', 'WaitForExit(15000)'):
            self.assertIn(marker,windows)


if __name__ == '__main__': unittest.main()
