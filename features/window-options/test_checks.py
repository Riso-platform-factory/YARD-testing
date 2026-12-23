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
    def test_second_window_requires_first_runtime_gpui_class_not_pid_alone(self):
        windows = (ROOT/'windows.ps1').read_text()
        self.assertIn('$firstClass = [DesktopInput]::GetWindowClassName($first)',windows)
        self.assertIn("if ($firstClass -cne 'Zed::Window')",windows)
        self.assertIn('Expected first YARD window class Zed::Window',windows)
        second = windows.split("Wait-Observation 'second YARD top-level window'",1)[1].split('Focus-Window $second',1)[0]
        self.assertIn('TopLevelWindowsOfClass($script:app.Id, $firstClass)',second)
        self.assertNotIn('::TopLevelWindows(',second)
        self.assertIn('$_ -ne $first',second)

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
        for marker in ('MoveWindow($first,30,40,780,560', 'Confirm-SessionForeground $second',
                       "SendWait('^q')", 'Test-SessionBounds final', 'WaitForExit(15000)'):
            self.assertIn(marker,windows)

    def test_windows_checks_focus_at_resize_and_only_first_window_activation_fails(self):
        windows = (ROOT/'windows.ps1').read_text()
        baseline = windows.index("Wait-Observation 'baseline session'")
        confirm = windows.index("Confirm-SessionForeground $second 'inactive resize'")
        resize = windows.index('MoveWindow($first,30,40,780,560')
        saved = windows.index('Test-SessionBounds inactive')
        self.assertLess(baseline,confirm)
        self.assertLess(confirm,resize)
        self.assertNotIn('python',windows[confirm:resize])
        after = windows[resize:saved]
        self.assertEqual(after.count('if ($foreground -eq $first)'),2)
        self.assertIn('if ($foreground -ne $second)',after)
        self.assertIn('Foreground moved away during inactive resize:',after)
        self.assertIn('First window remains inactive:',after)
        self.assertNotIn('Focus-Window',after)
        self.assertNotIn("throw 'Resize activated the inactive window.'",windows)
        for line in after.splitlines():
            if 'throw "Inactive resize activated' in line:
                self.assertIn('DescribeForeground($foreground)',line)
        helper = windows.split('function Confirm-SessionForeground',1)[1].split('function Run-FeatureCase',1)[0]
        self.assertIn('Focus-Window $Second',helper)
        self.assertIn('Driver-Log "Foreground before',helper)
        for line in helper.splitlines():
            if 'throw ' in line:
                self.assertIn('DescribeForeground($actual)',line)
        self.assertIn('class={1} process={2}',windows)
        self.assertIn('GetClassName(window, name, name.Capacity)',windows)
        self.assertIn('live.ProcessName',windows)
        self.assertIn("Confirm-SessionForeground $second 'active resize'",windows)
        self.assertIn("Confirm-SessionForeground $second 'normal Quit'",windows)


if __name__ == '__main__': unittest.main()
