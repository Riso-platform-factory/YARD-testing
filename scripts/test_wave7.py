"""Regression checks for stale evidence, privacy and saved-file comparisons."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


tour = module('tour-case')
sample = module('sample-checks')
features = module('features')


class RunnerEvidence(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.home = Path(self.folder.name)
        (self.home / 'logs').mkdir()

    def trace(self, fields):
        rows = [dict(kind='group-start', id=1, name='pdf-export', fields={}),
                dict(kind='line', group=1, level='DEBUG', fields=fields)]
        (self.home / 'logs/lifecycle.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))

    def test_previous_export_cannot_pass_new_export(self):
        self.trace({'result': 'saved'})
        with patch.object(tour.time, 'monotonic', side_effect=[0, 20]):
            with self.assertRaises(SystemExit):
                tour.check(self.home, {'group':'pdf-export', 'fields':{'result':'saved'}}, after=2)

    def test_new_export_result_is_observed(self):
        self.trace({'result': 'saved'})
        tour.check(self.home, {'group':'pdf-export', 'fields':{'result':'saved'}}, after=1)

    def test_private_fields_fail_even_when_operation_passes(self):
        self.trace({'result':'saved', 'path':'fixture'})
        with self.assertRaises(SystemExit):
            tour.privacy(self.home, {'privacy_groups':['pdf-export']})

    def test_fixture_content_in_log_message_fails(self):
        self.trace({'result':'saved', 'reason':'planted sample content'})
        with self.assertRaises(SystemExit):
            tour.privacy(self.home, {'privacy_groups':['pdf-export'], 'private_markers':['planted sample content']})

    def test_saved_files_must_exist_and_parse(self):
        with self.assertRaises(ValueError):
            sample.snapshot(self.home)
        (self.home / 'data').mkdir()
        p = self.home / 'data/session.json'
        p.write_text('{"windows":[]}')
        before = sample.snapshot(self.home)
        p.write_text('{"windows":[1]}')
        self.assertNotEqual(before, sample.snapshot(self.home))
        p.write_text('{')
        with self.assertRaises(ValueError):
            sample.snapshot(self.home)

    def test_old_and_new_features_can_be_selected_together(self):
        plan = features.selected_features('app-menu-bar,ui-design-rules,printing,three-system-checks')
        self.assertEqual(len(plan), 4)
        self.assertTrue(all(row['issue'] > 0 for row in features.issue_matrix(plan)))
        self.assertEqual(features.issue_matrix(features.selected_features('printing')), [])

    def test_known_native_finding_keeps_other_failures(self):
        path = Path(__file__).parents[1] / 'features/app-menu-bar/report.py'
        spec = importlib.util.spec_from_file_location('menu_report', path)
        menu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(menu)
        directory = self.home / 'amb-accessibility'
        directory.mkdir()
        (directory / 'known-yard-27.txt').write_text('Observed existing native defect')
        report = SimpleNamespace(ROOT=self.home, read_case=lambda name, os_name: dict(
            case=name, status='FAIL', detail='Unexpected diagnostic ERROR', evidence=[]))
        result = menu.rows(report, {'cases':{'linux':['amb-accessibility']}}, 'linux')[0]
        self.assertEqual(result['status'], 'FAIL')
        self.assertNotIn('Behaviour passed', result['detail'])
        self.assertEqual(result['known_issues'][0]['issue'], 'YARD#27')


if __name__ == '__main__':
    unittest.main()
