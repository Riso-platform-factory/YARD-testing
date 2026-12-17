"""Negative checks for native page evidence and completed-process privacy."""
import copy
import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from checks import check


def node(name, role='ControlType.Edit', focused=False, value=''):
    return dict(name=name, role=role, focused=focused, value=value)


class PageEvidence(unittest.TestCase):
    def test_open_requires_empty_value_and_real_placeholder_metadata(self):
        rows = [node('Settings', 'panel'), node('Search settings', 'entry', True)]
        rows[1]['placeholder'] = 'Search settings'
        check(rows, 'open')
        for change in ('value', 'placeholder'):
            broken = copy.deepcopy(rows)
            broken[1][change] = 'wrong'
            with self.subTest(change=change), self.assertRaises(AssertionError):
                check(broken, 'open')

    def test_atspi_text_uses_the_text_interface_method(self):
        # GI exposes Accessible.get_text() on the same object as Text.get_text;
        # an instance call can therefore resolve to the wrong signature.
        iface = SimpleNamespace(get_text=lambda: 'wrong Accessible method')
        text_api = SimpleNamespace(get_text=lambda text, start, end: 'language.locale')
        atspi = SimpleNamespace(Text=text_api, StateType=SimpleNamespace(FOCUSED=1))
        node = SimpleNamespace(get_state_set=lambda: SimpleNamespace(contains=lambda _: True),
            get_text_iface=lambda: iface, get_name=lambda: 'Search settings',
            get_attributes=lambda: {'placeholder-text': 'Search settings'},
            get_role_name=lambda: 'entry', get_child_count=lambda: 0)
        repository = SimpleNamespace(Atspi=atspi)
        with patch.dict('sys.modules', {'gi': SimpleNamespace(require_version=lambda *_: None),
                                       'gi.repository': repository}):
            spec = importlib.util.spec_from_file_location('page_atspi', Path(__file__).with_name('linux-a11y.py'))
            driver = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(driver)
        rows = []
        driver.snapshot(node, rows)
        self.assertEqual(rows[0]['value'], 'language.locale')

    def setUp(self):
        self.rows = [node('Settings', 'ControlType.Pane'),
                     node('Search settings', focused=True, value='language.locale'),
                     node('Locale')]

    def test_filter_requires_actual_input_focus_and_matching_fields(self):
        check(self.rows, 'filtered', value='language.locale')
        for change in ('focus', 'value', 'pane', 'match', 'unmatched', 'duplicate', 'dialog'):
            rows = copy.deepcopy(self.rows)
            if change == 'focus': rows[1]['focused'] = False
            if change == 'value': rows[1]['value'] = ''
            if change == 'pane': rows[0]['role'] = 'ControlType.Window'
            if change == 'match': rows.pop()
            if change == 'unmatched': rows.append(node('Proxy'))
            if change == 'duplicate': rows.append(copy.deepcopy(rows[1]))
            if change == 'dialog': rows.append(node('Settings', 'dialog'))
            with self.subTest(change=change), self.assertRaises(AssertionError):
                check(rows, 'filtered', value='language.locale')

    def test_empty_and_escape_require_native_evidence(self):
        rows = self.rows[:2] + [node('No settings match', 'label')]
        check(rows, 'empty')
        with self.assertRaises(AssertionError): check(rows + [node('Proxy')], 'empty')
        with self.assertRaises(AssertionError): check(rows[:2], 'empty')
        check([node('Name', focused=True)], 'closed')
        with self.assertRaises(AssertionError): check([node('Name')], 'closed')
        with self.assertRaises(AssertionError): check(rows + [node('Name', focused=True)], 'closed')

    def test_linux_and_localized_search(self):
        for row in self.rows:
            row['role'] = 'panel' if row['name'] == 'Settings' else 'entry'
        self.rows[0]['name'] = 'Cài đặt'
        self.rows[1]['name'] = 'Tìm cài đặt'
        self.rows[1].update(value='', placeholder='Tìm cài đặt')
        check(self.rows, 'open', search='Tìm cài đặt')

    def test_report_scans_all_finished_application_streams(self):
        spec = importlib.util.spec_from_file_location('page_report', Path(__file__).with_name('report.py'))
        report_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report_module)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            case = root / 'smoke'
            (case / 'home/logs').mkdir(parents=True)
            report = SimpleNamespace(ROOT=root, read_case=lambda *_: dict(
                case='smoke', status='PASS', detail='', evidence=[]))
            feature = dict(cases={'linux': ['smoke']}, private_markers=['canary'])
            self.assertEqual(report_module.rows(report, feature, 'linux')[0]['status'], 'PASS')
            for name in ('home/logs/lifecycle.jsonl', 'home/logs/yard.log.old', 'stdout.log', 'stderr.log'):
                path = case / name
                path.write_text('canary')
                self.assertEqual(report_module.rows(report, feature, 'linux')[0]['status'], 'FAIL')
                path.unlink()


if __name__ == '__main__':
    unittest.main()
