"""Typed NumberField stepping and precise per-step logging regressions."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
import io

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location('fc_checks', HERE / 'checks.py')
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)


class Checks(unittest.TestCase):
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
        self.assertEqual(manifest['commit'], 'c8a88574fa2a0307d36d3410379ead182876ea97')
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
        self.assertIn('fc_check ocr', linux)
        self.assertIn('Get-FcStringValue', windows)
        self.assertIn('$invoke.Invoke()', windows)
        self.assertNotIn('.SetValue(', windows)
        native = (HERE / 'linux-atspi.py').read_text()
        self.assertIn('increment_action_index(names)', native)
        self.assertIn('action.do_action(index)', native)
        self.assertIn('action.do_action(0)', native)
        self.assertNotIn('set_current_value(', native)


if __name__ == '__main__': unittest.main()
