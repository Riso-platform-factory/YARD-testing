"""Printing cancellation must observe the Windows backend and a finished group."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('tour_case', ROOT / 'scripts/tour-case.py')
tour = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tour)
MANIFEST = json.loads(Path(__file__).with_name('feature.json').read_text(encoding="utf-8-sig"))
STEPS = MANIFEST['runner']['printing-print-smoke-windows']['steps']


class PrintCancellation(unittest.TestCase):
    def test_cancel_requires_fresh_closed_windows_group_and_pages(self):
        expectation = STEPS[2]['trace']
        good = [dict(kind='group-start', id=1, name='print', fields={'backend': 'windows'}),
                dict(kind='line', group=1, fields={'result': 'cancelled', 'pages': 2}),
                dict(kind='group-end', id=1, outcome='success')]
        for scenario in ('good', 'missing-pages', 'wrong-backend', 'printed', 'open', 'failed', 'stale'):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as directory:
                rows = json.loads(json.dumps(good))
                if scenario == 'missing-pages': del rows[1]['fields']['pages']
                if scenario == 'wrong-backend': rows[0]['fields']['backend'] = 'portal'
                if scenario == 'printed': rows[1]['fields']['result'] = 'handed-off'
                if scenario == 'open': rows.pop()
                if scenario == 'failed': rows[2]['outcome'] = 'failure'
                home = Path(directory)
                (home / 'logs').mkdir()
                (home / 'logs/lifecycle.jsonl').write_text('\n'.join(map(json.dumps, rows)))
                with patch.object(tour.time, 'monotonic', side_effect=[0, 20]):
                    if scenario == 'good':
                        tour.check(home, expectation)
                    else:
                        with self.assertRaises(SystemExit):
                            tour.check(home, expectation, after=1 if scenario == 'stale' else 0)

    def test_windows_steps_cancel_before_observing_result(self):
        self.assertEqual(STEPS[0], {'click': 'Print'})
        self.assertEqual(STEPS[1], {'cancel_print_dialog': 'Print'})
        self.assertEqual(STEPS[3], {'screen': 'Cancelled'})


if __name__ == '__main__':
    unittest.main()
