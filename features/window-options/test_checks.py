import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import x11
import report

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


class RestartBounds(unittest.TestCase):
    @staticmethod
    def snapshot(state='windowed'):
        normal = list(checks.TARGET)
        outer = normal[:] if state == 'windowed' else [-8, -8, 1936, 1056]
        native = dict(state=state, scale=1, outer=outer, x_window=outer[:], screen=[0, 0, 1920, 1080],
                      client=[outer[0] + 8, outer[1] + 1,
                                                               outer[2] - 16, outer[3] - 9],
                      restore=normal)
        bounds = dict(state=state, **dict(zip(checks.AXES, normal)))
        saved = dict(version=1, display='display-1', bounds=bounds)
        restored = dict(kind='line', group=9, level='DEBUG', message='restored',
                        fields=dict(display='display-1', state=state))
        return dict(native=native, saved=saved, restore=[restored])

    def runs(self, state='windowed'):
        runs = {phase: self.snapshot(state) for phase in 'ABC'}
        runs['A']['restore'] = []
        if state == 'maximized':
            runs['before_maximize'] = self.snapshot()
        return runs

    def test_stable_windowed_and_maximized(self):
        for state in ('windowed', 'maximized'):
            checks.check_restarts(self.runs(state), state, 'windows')
            runs = self.runs(state)
            self.assertIsNone(checks.linux_finding(runs, state))
            checks.check_restarts(runs, state, 'linux')

    def test_powershell_utf8_bom_on_native_json(self):
        with tempfile.TemporaryDirectory() as folder:
            native = self.snapshot()['native']
            subprocess.run([sys.executable, str(ROOT / 'checks.py'), 'observe', folder, 'A', 'windows'],
                           input=(json.dumps(native) + '\r\n').encode('utf-8-sig'), check=True)
            actual = json.loads((Path(folder) / 'window-restart.json').read_bytes())
            self.assertEqual(actual['A']['native'], native)

    def known_linux_runs(self, state):
        runs = self.runs(state)
        if state == 'maximized':
            for key in 'ABC':
                native = runs[key]['native']
                for field in ('outer', 'x_window', 'client'):
                    native[field] = native['screen'][:]
                runs[key]['saved']['bounds'].update(x=0, y=0, width=1920, height=1080)
        for key in 'BC':
            native = runs[key]['native']
            native['state'] = 'windowed'
            if state == 'windowed':
                native['outer'][:2] = native['x_window'][:2] = [0, 0]
                native['client'][:2] = [8, 1]
        return runs

    def test_only_linux_accepts_exact_known_position_or_maximize_loss(self):
        for state in ('windowed', 'maximized'):
            with self.subTest(state=state):
                runs = self.known_linux_runs(state)
                self.assertTrue(checks.linux_finding(runs, state))
                checks.check_restarts(runs, state, 'linux')
                with self.assertRaises(AssertionError):
                    checks.check_restarts(runs, state, 'windows')
                runs['C']['native']['x_window'][0] = 30
                runs['C']['native']['client'][0] += 30
                with self.assertRaises(AssertionError):
                    checks.check_restarts(runs, state, 'linux')

    def test_known_position_or_maximize_loss_does_not_hide_other_regressions(self):
        for state in ('windowed', 'maximized'):
            for error in ('client width', 'client height', 'display', 'window.json', 'restore'):
                runs = self.known_linux_runs(state)
                last = runs['C']
                if error.startswith('client'):
                    last['native']['client'][2 if error == 'client width' else 3] -= 20
                elif error == 'display':
                    last['saved']['display'] = 'display-2'
                elif error == 'window.json':
                    last['saved']['bounds']['width'] -= 20
                else:
                    last['restore'] = []
                with self.subTest(state=state, error=error), self.assertRaisesRegex(AssertionError, error):
                    checks.check_restarts(runs, state, 'linux')

    def test_x11_frame_matches_window_json_despite_gtk_insets(self):
        runs = self.runs()
        for run in runs.values():
            run['native'].update(gtk_extents=[10] * 4, client=[90, 74, 840, 540])
        checks.check_restarts(runs, 'windowed', 'linux')
        runs['B']['native']['x_window'][0] += 2
        with self.assertRaisesRegex(AssertionError, 'B frame vs window.json x'):
            checks.check_restarts(runs, 'windowed', 'linux')

    def test_frame_must_match_saved_size_even_without_drift(self):
        runs = self.known_linux_runs('windowed')
        for key in 'ABC':
            runs[key]['saved']['bounds']['width'] += 20
        with self.assertRaisesRegex(AssertionError, 'initial frame vs window.json width'):
            checks.check_restarts(runs, 'windowed', 'linux')
        runs = self.known_linux_runs('windowed')
        runs['C']['native']['x_window'][2] -= 20
        with self.assertRaisesRegex(AssertionError, 'C frame vs window.json width'):
            checks.check_restarts(runs, 'windowed', 'linux')

    def test_known_observation_in_report_preserves_independent_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            name = 'window-restart-windowed'
            case = Path(folder) / name
            case.mkdir()
            (case / 'known-yard-227.txt').write_text('Both restarts moved to (0, 0).')
            for status in ('PASS', 'FAIL'):
                frame = SimpleNamespace(ROOT=case.parent, read_case=lambda *args: dict(
                    case=name, status=status, detail='Other checks', evidence=[]))
                row, = report.rows(frame, {'cases': {'linux': [name]}}, 'linux')
                self.assertEqual(row['status'], status)
                self.assertIn('Known: YARD#227', row['detail'])
                self.assertEqual('Behaviour passed' in row['detail'], status == 'PASS')
                self.assertEqual(row['known_issues'][0]['issue'], 'YARD#227')
                self.assertIn(name + '/known-yard-227.txt', row['evidence'])

    def test_one_pixel_rounding_passes(self):
        runs = self.runs()
        runs['B']['saved']['bounds']['x'] += 1
        runs['C']['native']['outer'][3] -= 1
        checks.check_restarts(runs, 'windowed', 'windows')

    def test_dpi_scales_native_tolerance_only(self):
        runs = self.runs()
        for run in runs.values():
            run['native']['scale'] = 2
        runs['C']['native']['client'][2] += 2
        checks.check_restarts(runs, 'windowed', 'windows')
        runs['C']['saved']['bounds']['width'] += 1.25
        with self.assertRaisesRegex(AssertionError, 'window.json width'):
            checks.check_restarts(runs, 'windowed', 'windows')

    def test_two_single_pixel_moves_fail_even_when_adjacent_pairs_would_pass(self):
        for axis in checks.AXES:
            with self.subTest(axis=axis), self.assertRaisesRegex(AssertionError, axis):
                runs = self.runs()
                runs['B']['saved']['bounds'][axis] += 1
                runs['C']['saved']['bounds'][axis] += 2
                checks.check_restarts(runs, 'windowed', 'linux')

    def test_native_drift_fails_with_unchanged_saved_file(self):
        for rect in ('outer', 'client', 'restore'):
            with self.subTest(rect=rect), self.assertRaisesRegex(AssertionError, rect):
                runs = self.runs('maximized')
                runs['B']['native'][rect][0] += 2
                runs['C']['native'][rect][0] += 2
                checks.check_restarts(runs, 'maximized', 'windows')

    def test_maximized_must_reopen_maximized_and_preserve_the_normal_rectangle(self):
        runs = self.runs('maximized')
        runs['B']['native']['state'] = 'windowed'
        with self.assertRaisesRegex(AssertionError, 'OS state'):
            checks.check_restarts(runs, 'maximized', 'linux')
        runs = self.runs('maximized')
        for phase in 'ABC':
            runs[phase]['saved']['bounds']['width'] = 1920
        with self.assertRaisesRegex(AssertionError, 'width'):
            checks.check_restarts(runs, 'maximized', 'windows')
        self.assertIsNotNone(checks.linux_maximize_bounds_finding(runs, 'maximized'))
        checks.check_restarts(runs, 'maximized', 'linux')

    def yard_234_runs(self):
        runs = self.runs('maximized')
        for phase in 'ABC':
            runs[phase]['saved']['bounds'].update(x=-10, y=-10, width=1940, height=1100)
            runs[phase]['native']['outer'] = [-10, -10, 1940, 1100]
            runs[phase]['native']['x_window'] = [-10, -10, 1940, 1100]
            runs[phase]['native']['client'] = [0, 0, 1920, 1080]
        return runs

    def run_maximized_cli(self, folder, runs, platform):
        case = Path(folder) / 'window-restart-maximized'
        home = case / 'home'
        (home / 'data').mkdir(parents=True, exist_ok=True)
        (home / 'logs').mkdir(exist_ok=True)
        trace = home / 'logs/lifecycle.jsonl'
        cmd = [sys.executable, str(ROOT / 'checks.py')]
        result = None
        for phase in ('before_maximize', 'A', 'B', 'C'):
            run = runs[phase]
            args = [str(case), phase, platform]
            if phase == 'before_maximize':
                (home / 'data/window.json').write_text(json.dumps(run['saved']))
            subprocess.run(cmd + ['observe'] + args, input=json.dumps(run['native']),
                           text=True, check=True)
            if phase == 'before_maximize':
                continue
            (home / 'data/window.json').write_text(json.dumps(run['saved']))
            group = dict(kind='group-start', id=9, name='window-bounds-restore',
                         fields=dict(file=str(home / 'data/window.json')))
            trace.write_text('\n'.join(map(json.dumps, [group] + run['restore'])))
            result = subprocess.run(cmd + ['quit'] + args, capture_output=True, text=True,
                                    env=dict(os.environ, RESULTS=folder))
            if phase != 'C':
                self.assertEqual(result.returncode, 0, result.stderr)
        return case, result

    def test_linux_maximized_saved_bounds_drift_is_known_234_and_windows_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            case, result = self.run_maximized_cli(folder, self.yard_234_runs(), 'linux')
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('Known: YARD#234 ', result.stdout)
            finding = case / 'known-yard-234.txt'
            self.assertTrue(finding.is_file())
            self.assertIn('before_maximize', finding.read_text(encoding='utf-8'))
            self.assertFalse((case / 'known-yard-227.txt').exists())
        with tempfile.TemporaryDirectory() as folder:
            case, result = self.run_maximized_cli(folder, self.yard_234_runs(), 'windows')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('window.json', result.stderr)
            self.assertNotIn('YARD#234', result.stdout)
            self.assertFalse((case / 'known-yard-234.txt').exists())

    def test_linux_maximized_234_does_not_hide_other_failures(self):
        for label, mutate, pattern in (
            ('state', lambda r: r['B']['native'].__setitem__('state', 'windowed'), 'OS state'),
            ('client width', lambda r: r['C']['native']['client'].__setitem__(2, 1900), 'X11 client width'),
            ('window.json width', lambda r: r['C']['saved']['bounds'].__setitem__('width', 1920), 'window.json width'),
            ('display', lambda r: r['C']['saved'].__setitem__('display', 'display-2'), 'display'),
            ('restore', lambda r: r['B'].__setitem__('restore', []), 'window-bounds-restore'),
        ):
            with self.subTest(label=label):
                runs = self.yard_234_runs()
                mutate(runs)
                with self.assertRaisesRegex(AssertionError, pattern):
                    checks.check_restarts(runs, 'maximized', 'linux')
                if label == 'window.json width':
                    self.assertIsNone(checks.linux_maximize_bounds_finding(runs, 'maximized'))

    def test_known_234_observation_in_report_preserves_independent_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            name = 'window-restart-maximized'
            case = Path(folder) / name
            case.mkdir()
            (case / 'known-yard-234.txt').write_text('Saved maximized bounds differed from before_maximize.')
            for status in ('PASS', 'FAIL'):
                frame = SimpleNamespace(ROOT=case.parent, read_case=lambda *args: dict(
                    case=name, status=status, detail='Other checks', evidence=[]))
                row, = report.rows(frame, {'cases': {'linux': [name]}}, 'linux')
                self.assertEqual(row['status'], status)
                self.assertIn('Known: YARD#234', row['detail'])
                self.assertEqual('Behaviour passed' in row['detail'], status == 'PASS')
                self.assertEqual(row['known_issues'][0]['issue'], 'YARD#234')
                self.assertIn(name + '/known-yard-234.txt', row['evidence'])

    def test_restore_requires_state_and_display_on_each_restart(self):
        for phase in 'BC':
            for key in ('display', 'state'):
                runs = self.runs()
                runs[phase]['restore'][0]['fields'][key] = 'wrong'
                with self.assertRaisesRegex(AssertionError, 'window-bounds-restore'):
                    checks.check_restarts(runs, 'windowed', 'linux')

    def test_missing_save_or_restore_fails_even_with_identical_native_rectangles(self):
        for key, value in [('saved', None), ('restore', [])]:
            runs = self.runs()
            runs['B'][key] = value
            with self.subTest(key=key), self.assertRaises(AssertionError):
                checks.check_restarts(runs, 'windowed', 'linux')

    def test_x11_uses_absolute_position_and_requires_both_maximize_atoms(self):
        info = ('  Absolute upper-left X:  -4\n  Absolute upper-left Y:  3\n'
                '  Relative upper-left X:  0\n  Width: 1920\n  Height: 1080\n')
        for count, state in enumerate(('windowed', 'partial', 'maximized')):
            flags = '_NET_WM_STATE(ATOM) = ' + ', '.join(x11.MAXIMIZED[:count])
            props = ('_NET_FRAME_EXTENTS(CARDINAL) = 4, 5, 25, 6\n'
                     '_GTK_FRAME_EXTENTS(CARDINAL) = 10, 10, 10, 10\n' + flags)
            responses = ['_NET_FRAME_EXTENTS: not found.', props, info, props, info, info]
            with patch.object(subprocess, 'check_output', side_effect=responses), patch.object(x11.time, 'sleep'):
                observed = x11.observe('42')
            self.assertEqual(observed['x_window'], [-4, 3, 1920, 1080])
            self.assertEqual(observed['outer'], [-8, -22, 1929, 1111])
            self.assertEqual(observed['client'], [6, 13, 1900, 1060])
            self.assertEqual(observed['state'], state)

    def test_failed_case_retains_all_three_saves_and_per_launch_restore_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            case = Path(folder) / 'window-restart-windowed'
            home = case / 'home'
            (home / 'data').mkdir(parents=True)
            (home / 'logs').mkdir()
            trace = home / 'logs/lifecycle.jsonl'
            for index, (phase, run) in enumerate(self.runs().items()):
                args = [str(case), phase, 'linux']
                cmd = [sys.executable, str(ROOT / 'checks.py')]
                subprocess.run(cmd + ['observe'] + args, input=json.dumps(run['native']),
                               text=True, check=True)
                run['saved']['bounds']['x'] += index
                (home / 'data/window.json').write_text(json.dumps(run['saved']))
                group = dict(kind='group-start', id=9, name='window-bounds-restore',
                             fields=dict(file=str(home / 'data/window.json')))
                trace.write_text('\n'.join(map(json.dumps, [group] + run['restore'])))
                result = subprocess.run(cmd + ['quit'] + args, capture_output=True, text=True,
                                        env=dict(os.environ, RESULTS=folder))
                if phase != 'C':
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertFalse(trace.exists())
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('window.json x drift', result.stderr)
                    self.assertTrue(trace.exists())
            evidence = json.loads((case / 'window-restart.json').read_bytes())
            self.assertEqual([evidence[p]['saved']['bounds']['x'] for p in 'ABC'], [80, 81, 82])
            self.assertEqual(evidence['B']['restore'][1]['fields']['state'], 'windowed')
            self.assertEqual(evidence['C']['native']['outer'], list(checks.TARGET))


class WindowFrameAndInheritTests(unittest.TestCase):
    def test_inherits_active_checks_resized_maximized_and_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            logs = home / 'logs'
            logs.mkdir()
            trace = [
                {'kind': 'group-start', 'id': 1, 'name': 'window-open', 'fields': {}},
                {'kind': 'line', 'group': 1, 'level': 'DEBUG', 'message': 'geometry', 'fields': {'source': 'default', 'width': 800, 'height': 600}},
                {'kind': 'group-start', 'id': 2, 'name': 'window-open', 'fields': {}},
                {'kind': 'line', 'group': 2, 'level': 'DEBUG', 'message': 'geometry', 'fields': {'source': 'active', 'width': 920, 'height': 620}},
            ]
            (logs / 'lifecycle.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in trace), encoding='utf-8')
            first = {'state': 'windowed', 'scale': 1, 'client': [80, 64, 920, 620]}
            second = {'state': 'windowed', 'scale': 1, 'client': [110, 94, 920, 620]}
            checks.check_new_inherits_active(home, 'windowed', first, second, after_line=2, platform='linux')

            bad_size = {'state': 'windowed', 'scale': 1, 'client': [110, 94, 800, 600]}
            with self.assertRaises(AssertionError):
                checks.check_new_inherits_active(home, 'windowed', first, bad_size, after_line=2, platform='linux')

            with self.assertRaises(AssertionError):
                checks.check_new_inherits_active(home, 'windowed', first, second, after_line=4, platform='linux')

            max_first = {'state': 'maximized', 'scale': 1, 'client': [0, 0, 1920, 1080]}
            max_second = {'state': 'maximized', 'scale': 1, 'client': [0, 0, 1920, 1080]}
            checks.check_new_inherits_active(home, 'maximized', max_first, max_second, after_line=2, platform='windows')

            not_max = {'state': 'windowed', 'scale': 1, 'client': [100, 100, 860, 560]}
            with self.assertRaises(AssertionError):
                checks.check_new_inherits_active(home, 'maximized', max_first, not_max, after_line=2, platform='windows')

            offscreen = {'state': 'windowed', 'scale': 1, 'client': [2000, 2000, 920, 620],
                         'x_window': [2000, 2000, 920, 620], 'screen': [0, 0, 1920, 1080]}
            with self.assertRaises(AssertionError):
                checks.check_new_inherits_active(home, 'windowed', first, offscreen, after_line=2, platform='linux')

            bad_dims = logs / 'lifecycle.jsonl'
            bad_dims.write_text('\n'.join([
                json.dumps({'kind': 'group-start', 'id': 1, 'name': 'window-open', 'fields': {}}),
                json.dumps({'kind': 'line', 'group': 1, 'level': 'DEBUG', 'message': 'resolved window size',
                            'fields': {'source': 'active', 'width': 0, 'height': 620}}),
            ]) + '\n')
            with self.assertRaises(AssertionError):
                checks.check_new_inherits_active(home, 'windowed', first, second, after_line=0, platform='linux')

    def test_feature_json_enables_yard_app_debug_for_source_active(self):
        feature = json.loads((ROOT / 'feature.json').read_text(encoding='utf-8'))
        self.assertIn('yard_app', feature.get('lifecycle_targets', []))

    def test_xcursor_image_signature_matching(self):
        resize_pixels = [0xFF000000, 0xFFFFFFFF, 0xFFFFFFFF, 0xFF000000]
        other_pixels = [0xFF000000, 0xFF000000, 0xFFFFFFFF, 0xFFFFFFFF]
        sig = x11.cursor_signature(2, 2, 1, 1, resize_pixels)
        theme = [
            ('left_ptr', x11.cursor_signature(2, 2, 0, 0, other_pixels)),
            ('ns-resize', x11.cursor_signature(2, 2, 1, 1, resize_pixels)),
        ]
        self.assertEqual(x11.match_cursor_image(sig, theme), 'ns-resize')
        self.assertEqual(x11.match_cursor_image(x11.cursor_signature(2, 2, 0, 1, resize_pixels), theme), '')
        self.assertEqual(x11.match_cursor_image(x11.cursor_signature(2, 2, 1, 1, [0, 0, 0, 0]), theme), '')
        self.assertIn('image matching could not identify it', (ROOT / 'linux.sh').read_text(encoding='utf-8'))

    def test_frame_resize_points_cursors_and_deltas(self):
        pts = checks.frame_resize_points([120, 90, 860, 560], [10, 10, 10, 10])
        self.assertEqual(set(pts), {'top', 'bottom', 'left', 'right', 'top-left', 'top-right', 'bottom-left', 'bottom-right'})
        # Edge points sit inside the 10px shadow band; inner points sit past the 15px corner band.
        self.assertEqual(pts['top-left']['edge'], [125, 95])
        self.assertEqual(pts['top-left']['inner'], [136, 106])
        self.assertTrue(checks.frame_resize_cursor_ok('top', 'ns-resize'))
        self.assertTrue(checks.frame_resize_cursor_ok('top-left', 'nwse-resize'))
        self.assertTrue(checks.frame_resize_cursor_ok('right', 'sb_h_double_arrow'))
        self.assertFalse(checks.frame_resize_cursor_ok('left', 'left_ptr'))
        self.assertTrue(checks.is_any_resize_cursor('ew-resize'))
        self.assertFalse(checks.is_any_resize_cursor('left_ptr'))

        checks.check_frame_resize_delta('right', [120, 90, 860, 560], [120, 90, 900, 560], expect_resize=True)
        checks.check_frame_resize_delta('top-left', [120, 90, 860, 560], [80, 50, 900, 600], expect_resize=True)
        checks.check_frame_resize_delta('top', [120, 90, 860, 560], [120, 50, 860, 560], expect_resize=False)
        with self.assertRaises(AssertionError):
            checks.check_frame_resize_delta('right', [120, 90, 860, 560], [120, 90, 860, 560], expect_resize=True)
        with self.assertRaises(AssertionError):
            checks.check_frame_resize_delta('right', [120, 90, 860, 560], [120, 90, 900, 560], expect_resize=False)


class WindowDecorationsTests(unittest.TestCase):
    CLIENT = {
        'motif_hints': [2, 0, 0, 0, 0],
        'gtk_extents': [10, 10, 10, 10],
        'frame_extents': [0, 0, 0, 0],
    }
    SERVER = {
        'motif_hints': [2, 0, 1, 0, 0],
        'gtk_extents': [0, 0, 0, 0],
        'frame_extents': [4, 4, 24, 4],
    }

    def test_motif_hints_parsing_and_observe(self):
        self.assertEqual(
            x11.motif_hints('_MOTIF_WM_HINTS(_MOTIF_WM_HINTS) = 0x2, 0x0, 0x0, 0x0, 0x0\n'),
            [2, 0, 0, 0, 0],
        )
        self.assertEqual(
            x11.motif_hints('_MOTIF_WM_HINTS(_MOTIF_WM_HINTS) = 2, 0, 1, 0, 0\n'),
            [2, 0, 1, 0, 0],
        )
        self.assertIsNone(x11.motif_hints('_MOTIF_WM_HINTS:  not found.\n'))
        self.assertIsNone(x11.motif_hints('_MOTIF_WM_HINTS(_MOTIF_WM_HINTS) = 0x2, 0x0\n'))

        info = ('  Absolute upper-left X:  10\n  Absolute upper-left Y:  20\n'
                '  Width: 800\n  Height: 600\n')
        props = ('_NET_FRAME_EXTENTS(CARDINAL) = 4, 4, 24, 4\n'
                 '_GTK_FRAME_EXTENTS(CARDINAL) = 0, 0, 0, 0\n'
                 '_MOTIF_WM_HINTS(_MOTIF_WM_HINTS) = 0x2, 0x0, 0x1, 0x0, 0x0\n'
                 '_NET_WM_STATE(ATOM) = \n')
        with patch.object(subprocess, 'check_output', side_effect=[props, info, props, info, info]), \
                patch.object(x11.time, 'sleep'):
            observed = x11.observe('99')
        self.assertEqual(observed['motif_hints'], [2, 0, 1, 0, 0])
        self.assertEqual(observed['gtk_extents'], [0, 0, 0, 0])
        self.assertEqual(observed['frame_extents'], [4, 4, 24, 4])

    def test_write_decorations_settings_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            checks.write_decorations_settings(home, 'server')
            self.assertEqual(
                json.loads((home / 'config/settings.json').read_text(encoding='utf-8')),
                {'window': {'decorations': 'server'}},
            )
            self.assertFalse((home / 'config/settings.json.tmp').exists())
            with self.assertRaises(AssertionError):
                checks.write_decorations_settings(home, 'invalid')

    def test_check_decorations_state_accepts_expected_and_rejects_mismatches(self):
        checks.check_decorations_state('client', self.CLIENT)
        checks.check_decorations_state('server', self.SERVER)
        checks.check_decorations_state('server', {**self.SERVER, 'gtk_extents': None})

        with self.assertRaises(AssertionError):
            checks.check_decorations_state('client', self.SERVER)
        with self.assertRaises(AssertionError):
            checks.check_decorations_state('server', self.CLIENT)
        with self.assertRaises(AssertionError):
            checks.check_decorations_state('client', {**self.CLIENT, 'motif_hints': None})
        with self.assertRaises(AssertionError):
            checks.check_decorations_state('client', {**self.CLIENT, 'motif_hints': [0, 0, 0, 0, 0]})
        with self.assertRaises(AssertionError):
            checks.check_decorations_state('client', {**self.CLIENT, 'gtk_extents': [0, 0, 0, 0]})
        with self.assertRaises(AssertionError):
            checks.check_decorations_state('client', {**self.CLIENT, 'frame_extents': [4, 4, 24, 4]})
        with self.assertRaises(AssertionError):
            checks.check_decorations_state('server', {**self.SERVER, 'gtk_extents': [10, 10, 10, 10]})
        with self.assertRaises(AssertionError):
            checks.check_decorations_state('server', {**self.SERVER, 'frame_extents': [0, 0, 0, 0]})
        with self.assertRaises(AssertionError):
            checks.check_decorations_state('server', {**self.SERVER, 'frame_extents': [4, 4, 0, 4]})

    def test_check_decorations_trace_validates_groups_and_debug_line(self):
        def write_trace(home, rows):
            logs = home / 'logs'
            logs.mkdir(exist_ok=True)
            (logs / 'lifecycle.jsonl').write_text(
                ''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8'
            )

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            write_trace(home, [])
            checks.check_decorations_trace(home, [])
            with self.assertRaises(AssertionError):
                checks.check_decorations_trace(home, ['server'])

            server_rows = [
                {'kind': 'group-start', 'id': 1, 'name': 'window-decorations',
                 'fields': {'decorations': 'server', 'windows': 1}},
                {'kind': 'line', 'group': 1, 'level': 'DEBUG', 'message': 'requested', 'fields': {}},
                {'kind': 'group-end', 'id': 1, 'outcome': 'success'},
            ]
            write_trace(home, server_rows)
            checks.check_decorations_trace(home, ['server'])
            with self.assertRaises(AssertionError):
                checks.check_decorations_trace(home, ['client'])

            client_rows = server_rows + [
                {'kind': 'group-start', 'id': 2, 'name': 'window-decorations',
                 'fields': {'decorations': 'client', 'windows': 1}},
                {'kind': 'line', 'group': 2, 'level': 'DEBUG', 'message': 'requested', 'fields': {}},
                {'kind': 'group-end', 'id': 2, 'outcome': 'success'},
            ]
            write_trace(home, client_rows)
            checks.check_decorations_trace(home, ['server', 'client'])
            with self.assertRaises(AssertionError):
                checks.check_decorations_trace(home, ['server'])

            wrong_windows = [
                {'kind': 'group-start', 'id': 1, 'name': 'window-decorations',
                 'fields': {'decorations': 'server', 'windows': 2}},
                {'kind': 'line', 'group': 1, 'level': 'DEBUG', 'message': 'requested', 'fields': {}},
            ]
            write_trace(home, wrong_windows)
            with self.assertRaisesRegex(AssertionError, 'windows='):
                checks.check_decorations_trace(home, ['server'])

            missing_debug = [
                {'kind': 'group-start', 'id': 1, 'name': 'window-decorations',
                 'fields': {'decorations': 'server', 'windows': 1}},
                {'kind': 'line', 'group': 1, 'level': 'INFO', 'message': 'requested', 'fields': {}},
            ]
            write_trace(home, missing_debug)
            with self.assertRaisesRegex(AssertionError, 'requested'):
                checks.check_decorations_trace(home, ['server'])

    def test_check_no_yard_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with self.assertRaisesRegex(AssertionError, 'Missing yard.log'):
                checks.check_no_yard_errors(home)
            logs = home / 'logs'
            logs.mkdir()
            log = logs / 'yard.log'
            log.write_text(
                '2027-01-02T00:00:00Z INFO [yard_log::diagnostic_log] yard starting\n'
                '2027-01-02T00:00:01Z WARN [yard_shell::window] minor warning\n'
                '2027-01-02T00:00:02Z ERROR [other_crate::foo] unrelated error\n',
                encoding='utf-8',
            )
            checks.check_no_yard_errors(home)
            log.write_text(
                log.read_text(encoding='utf-8')
                + '2027-01-02T00:00:03Z ERROR [yard_app::startup] boom\n',
                encoding='utf-8',
            )
            with self.assertRaisesRegex(AssertionError, 'yard_app::startup'):
                checks.check_no_yard_errors(home)

    def test_feature_manifest_registers_linux_only_decorations_case(self):
        feature = json.loads((ROOT / 'feature.json').read_text(encoding='utf-8'))
        self.assertIn('window-decorations', feature['cases']['linux'])
        self.assertNotIn('window-decorations', feature['cases']['windows'])
        self.assertEqual(feature['runner']['window-decorations'], {'value': 'sizes', 'steps': []})
        linux = (ROOT / 'linux.sh').read_text(encoding='utf-8')
        for marker in ('window_decorations_case', 'decorations-initial', 'decorations-server',
                       'decorations-client', 'decorations-errors'):
            self.assertIn(marker, linux)


if __name__ == '__main__': unittest.main()
