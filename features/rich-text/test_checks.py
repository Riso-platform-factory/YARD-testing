import copy
import importlib.util
from pathlib import Path
import unittest
import tempfile
import json
from types import SimpleNamespace

spec = importlib.util.spec_from_file_location('rich_checks', Path(__file__).with_name('checks.py'))
c = importlib.util.module_from_spec(spec); spec.loader.exec_module(c)


class Checks(unittest.TestCase):
    def test_report_rechecks_native_tree(self):
        spec = importlib.util.spec_from_file_location('rich_report', Path(__file__).with_name('report.py'))
        report_module = importlib.util.module_from_spec(spec); spec.loader.exec_module(report_module)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); folder = root / 'rich-text-links-smoke'; folder.mkdir()
            feature = {'cases': {'linux': [folder.name]}}
            report = SimpleNamespace(ROOT=root, read_case=lambda *args: dict(case=folder.name, status='PASS', detail='', evidence=[]))
            self.assertEqual(report_module.rows(report, feature, 'linux')[0]['status'], 'FAIL')
            (folder / 'linked-tree.json').write_text(json.dumps(self.fixture()))
            self.assertEqual(report_module.rows(report, feature, 'linux')[0]['status'], 'PASS')
            broken = self.fixture(); broken[0]['name'] = 'duplicate'
            (folder / 'linked-tree.json').write_text(json.dumps(broken))
            self.assertEqual(report_module.rows(report, feature, 'linux')[0]['status'], 'FAIL')

    def test_native_hooks_run_before_privacy_check(self):
        root = Path(__file__).resolve().parents[2]
        linux = (root / 'scripts/tour-case.sh').read_text()
        windows = (root / 'scripts/tour-case.ps1').read_text()
        self.assertLess(linux.index('then tour_native_check'), linux.index('tour_spec privacy'))
        self.assertLess(windows.index('Test-TourNativeEvidence }'), windows.index('privacy --home'))
    def fixture(self):
        rows = []
        for sample in c.SAMPLES:
            parent = len(rows)
            rows.append(dict(id=parent, parent=None, role='grouping', name='', value=''))
            for kind, name in sample:
                rows.append(dict(id=len(rows), parent=parent, role=kind, name=name))
        return rows

    def test_ordered_text_once_on_each_adapter(self):
        for windows in (False, True):
            rows = self.fixture()
            if windows:
                for row in rows:
                    row['role'] = {'grouping':'ControlType.Group', 'label':'ControlType.Text', 'link':'ControlType.Hyperlink'}[row['role']]
            c.check_tree(rows)
            for mutation in ('name', 'value', 'missing', 'order', 'duplicate'):
                changed = copy.deepcopy(rows)
                if mutation in ('name', 'value'): changed[0][mutation] = 'Open website or Open email.'
                elif mutation == 'missing': del changed[2]
                elif mutation == 'order': changed[1], changed[2] = changed[2], changed[1]
                else: changed.insert(2, dict(changed[2], id=99))
                with self.subTest(windows=windows, mutation=mutation), self.assertRaises(AssertionError): c.check_tree(changed)


if __name__ == '__main__': unittest.main()
