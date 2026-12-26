"""Typed NumberField stepping and precise per-step logging regressions."""
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest
from contextlib import redirect_stdout
import io
import ast
from types import SimpleNamespace
from unittest.mock import Mock

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location('fc_checks', HERE / 'checks.py')
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)


class Checks(unittest.TestCase):
    def test_thumb_drag_requires_direction_and_release(self):
        with redirect_stdout(io.StringIO()):
            c.check_thumb_drag(50, 81, 81)
        for samples in ((100, 80, 80), (50, 50, 50), (50, 20, 20), (50, 51, 51),
                        (50, 80, 20), (50, 80, 81), (50, 101, 101)):
            with self.subTest(samples=samples), self.assertRaises(SystemExit):
                c.check_thumb_drag(*samples)
        manifest = json.loads((HERE / 'feature.json').read_text())
        for system, filename, drag, move in (
            ('windows', 'windows.ps1', '[DesktopInput]::Drag(', '[DesktopInput]::SetCursorPos('),
            ('linux', 'linux.sh', 'fc_drag ', 'xdotool mousemove '),
        ):
            self.assertIn('fc-sliders', manifest['cases'][system])
            case = (HERE / filename).read_text().split('        fc-sliders', 1)[1]
            self.assertLess(case.index(drag), case.index(move))
            self.assertLess(case.index(move), case.index('thumb-drag'))


    def test_linux_radio_lookup_distinguishes_duplicate_view_options(self):
        source = (HERE / 'linux-atspi.py').read_text()
        find = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'find_node')
        view, disabled = Mock(), Mock()
        view.get_parent.return_value.get_name.return_value = 'View'
        disabled.get_parent.return_value.get_name.return_value = 'Disabled view'
        namespace = dict(time=time,
                         iter_app_nodes=lambda pid: [(disabled, (0,)), (view, (1,))],
                         describe=lambda node, path: dict(name='Grid', role='radio button'))
        exec(compile(ast.Module(body=[find], type_ignores=[]), 'find_node', 'exec'), namespace)
        for group, expected in (('View', view), ('Disabled view', disabled)):
            _, actual = namespace['find_node'](1, 'Grid', 'radio button', parent_name=group, timeout=0.1)
            self.assertIs(actual, expected)

    def test_linux_reveals_target_before_returning_pointer_bounds(self):
        source = (HERE / 'linux-atspi.py').read_text()
        node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'visible_node')
        off = {'identity':'same-node', 'bounds':dict(x=72, y=825, w=543, h=32)}
        on = {'identity':'same-node', 'bounds':dict(x=72, y=375, w=543, h=32)}
        find = Mock(side_effect=[(off, None), (off, None), (on, None)])
        native = SimpleNamespace(check_output=Mock(side_effect=['44\n', 'X=8\nY=0\nWIDTH=1008\nHEIGHT=712', 'X=8\nY=0\nWIDTH=1008\nHEIGHT=712']), run=Mock())
        namespace = dict(find_node=find, subprocess=native, time=SimpleNamespace(sleep=lambda _:None), target_visible=c.target_visible)
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'visible_node', 'exec'), namespace)
        result, _ = namespace['visible_node'](1, 'Font size')
        self.assertEqual(result, on)
        self.assertEqual(native.run.call_count, 1)
        self.assertEqual(native.run.call_args.args[0][-1], '5')
        self.assertEqual(find.call_args.kwargs['identity'], 'same-node')
    def test_off_window_nodes_are_not_valid_pointer_or_crop_targets(self):
        viewport = dict(x=8, y=0, w=1008, h=712)
        self.assertTrue(c.target_visible(dict(x=72, y=475, w=543, h=32), viewport))
        for bounds in (dict(x=72, y=825, w=543, h=32), dict(x=72, y=-20, w=543, h=32),
                       dict(x=72, y=475, w=0, h=0), dict(x=1000, y=475, w=543, h=32)):
            self.assertFalse(c.target_visible(bounds, viewport))
        native = (HERE / 'linux-atspi.py').read_text()
        self.assertIn('identity=identity', native)
        self.assertIn('visible_node(args.pid', native)
        windows = (HERE / 'windows.ps1').read_text()
        for function in ('Click-FcNode', 'Capture-FcCrop', 'Capture-FcBelowCrop'):
            section = windows.split('function ' + function, 1)[1].split('\nfunction ', 1)[0]
            self.assertIn('Ensure-FcVisible $Element', section)
        self.assertIn('$crop.Width -le 0 -or $crop.Height -le 0', windows)

    def test_stale_disabled_action_is_not_invoked_until_available(self):
        action = Mock()
        action.get_n_actions.side_effect = [0, 1]
        action.do_action.return_value = True
        button = SimpleNamespace(get_action_iface=lambda: action)
        self.assertFalse(c.invoke_increment_button(button))
        action.do_action.assert_not_called()
        self.assertTrue(c.invoke_increment_button(button))
        action.do_action.assert_called_once_with(0)
        action.do_action.return_value = False
        action.get_n_actions.side_effect = None
        action.get_n_actions.return_value = 1
        self.assertFalse(c.invoke_increment_button(button))
    def test_only_an_increment_action_is_chosen(self):
        self.assertEqual(c.increment_action_index(['set value', 'Increment', 'decrement']), 1)
        self.assertEqual(c.increment_action_index(['increase']), 0)
        self.assertIsNone(c.increment_action_index(['set value', 'click']))
        self.assertIsNone(c.increment_action_index([None]))
    def test_exact_changed_count_and_no_commit_for_a_step(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary); logs = home / 'logs'; logs.mkdir()
            trace = logs / 'lifecycle.jsonl'
            prefix = [dict(kind='group-start', id=1, name='number-field-commit', fields={})]
            for expected in (0, 1):
                for actual, commit in ((expected, False), (expected + 1, False), (expected, True)):
                    rows = prefix + [dict(kind='group-start', id=i + 2, name='form-control-change', fields={'control':'number_field'}) for i in range(actual)]
                    if commit: rows.append(dict(kind='group-start', id=99, name='number-field-commit', fields={}))
                    trace.write_text(''.join(json.dumps(r) + '\n' for r in rows))
                    with redirect_stdout(io.StringIO()):
                        if actual == expected and not commit:
                            c.check_trace(['typed-step', str(home), '1', str(expected)])
                        else:
                            with self.assertRaises(SystemExit): c.check_trace(['typed-step', str(home), '1', str(expected)])
            trace.write_text('')
            with self.assertRaises(SystemExit): c.check_trace(['typed-step', str(home), '0', '1'])

    def test_native_and_key_cases_start_with_uncommitted_text(self):
        manifest = json.loads((HERE / 'feature.json').read_text())
        self.assertEqual(manifest['commit'], '5b73d8776d822ef584cca196b34e4d98c18eded7')
        for system in ('linux', 'windows'):
            self.assertIn('fc-number-typed-stepping', manifest['cases'][system])
        linux = (HERE / 'linux.sh').read_text().split('        fc-number-typed-stepping)')[1].split('        fc-sliders)')[0]
        windows = (HERE / 'windows.ps1').read_text().split('        fc-number-typed-stepping {')[1].split('        fc-sliders {')[0]
        self.assertIn('13 key 14 0', linux)
        self.assertIn('20.4 native 21 1', linux)
        self.assertIn('99 key 72 1', linux)
        self.assertIn('20 native 21 1', linux)
        for source in (linux, windows):
            self.assertNotIn(' Return', source)
            self.assertIn('typed-step', source)
        self.assertIn('fc_atspi step', linux)
        self.assertIn('atspi_frame_ocr form-controls', linux)
        self.assertIn('Get-FcStringValue', windows)
        self.assertIn('$invoke.Invoke()', windows)
        self.assertNotIn('.SetValue(', windows)
        native = (HERE / 'linux-atspi.py').read_text()
        self.assertIn('increment_action_index(names)', native)
        self.assertIn('action.do_action(index)', native)
        self.assertIn('invoke_increment_button(button)', native)
        self.assertNotIn('set_current_value(', native)


if __name__ == '__main__': unittest.main()
