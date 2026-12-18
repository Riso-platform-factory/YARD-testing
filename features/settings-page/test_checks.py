"""Negative checks for native page evidence and completed-process privacy."""
import copy
import importlib.util
from pathlib import Path
import tempfile
import io
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from checks import check


def load_native_driver(name, path, atspi):
    repository = SimpleNamespace(Atspi=atspi, GLib=SimpleNamespace(Error=type('BusError', (Exception,), {})))
    with patch.dict('sys.modules', {'gi': SimpleNamespace(require_version=lambda *_: None),
                                   'gi.repository': repository}):
        spec = importlib.util.spec_from_file_location(name, path)
        driver = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(driver)
    return driver


def node(name, role='ControlType.Edit', focused=False, value=''):
    return dict(name=name, role=role, focused=focused, value=value)


def general():
    return node('Settings › General', 'label')


class PageEvidence(unittest.TestCase):
    def test_breadcrumb_uses_linux_text_interface(self):
        rows=[node('Settings','panel'),node('Search settings','entry',True),dict(general(),name='',value='',text='Settings › General')]
        rows[1]['placeholder']='Search settings'
        check(rows,'open')
        rows[-1]['text']=''
        rows[-1]['value']='Settings › General'
        with self.assertRaises(AssertionError):check(rows,'open')

    def test_null_attributes_are_valid_and_missing_desktop_has_bounded_clear_failure(self):
        atspi = SimpleNamespace(StateType=SimpleNamespace(FOCUSED=1), init=lambda: None,
                                get_desktop=lambda _: None)
        driver = load_native_driver('null_atspi', Path(__file__).with_name('linux-a11y.py'), atspi)
        element = SimpleNamespace(get_state_set=lambda: SimpleNamespace(contains=lambda _: False),
            get_text_iface=lambda: None, get_name=lambda: '', get_role_name=lambda: 'panel',
            get_attributes=lambda: None, get_child_count=lambda: 0)
        rows = []
        driver.snapshot(element, rows)
        self.assertEqual(rows[0]['placeholder'], '')
        with self.assertRaisesRegex(driver.ObservationPending, 'node unavailable'):
            driver.snapshot(None, [])
        with patch.object(driver.time, 'monotonic', side_effect=[0, 0, 2]), \
             patch.object(driver.time, 'sleep'), self.assertRaisesRegex(
                 SystemExit, 'Timed out after 1s.*desktop unavailable'):
            driver.observe(42, 'open', 'unused.json', seconds=1)

    def test_unexpected_native_error_prints_traceback_instead_of_being_hidden(self):
        app = SimpleNamespace(get_process_id=lambda: 42)
        desktop = SimpleNamespace(get_child_count=lambda: 1, get_child_at_index=lambda _: app)
        driver = load_native_driver('broken_atspi', Path(__file__).with_name('linux-a11y.py'),
            SimpleNamespace(init=lambda: None, get_desktop=lambda _: desktop))
        stderr = io.StringIO()
        with patch.object(driver, 'snapshot', side_effect=ValueError('unexpected API defect')), \
             patch('sys.stderr', stderr), self.assertRaisesRegex(SystemExit, 'Unexpected error observing Settings'):
            driver.observe(42, 'open', 'unused.json')
        self.assertIn('Traceback', stderr.getvalue())
        self.assertIn('ValueError: unexpected API defect', stderr.getvalue())

    def test_crop_waits_for_usable_bounds_and_rejects_null_bounds_clearly(self):
        driver = load_native_driver('crop_atspi', Path(__file__).parents[1] / 'text-area/linux-atspi.py',
                                     SimpleNamespace())
        good = dict(name='Search settings', role='entry', bounds=dict(x=1, y=2, w=100, h=22))
        bad = dict(good, bounds=None)
        with patch.object(driver, 'iter_app_nodes', return_value=[(object(), ())]), \
             patch.object(driver, 'describe', side_effect=[bad, good]), \
             patch.object(driver.time, 'sleep'):
            found, _ = driver.find_node(42, 'Search settings', require_bounds=True)
        self.assertEqual(found['bounds'], good['bounds'])
        with self.assertRaisesRegex(SystemExit, 'no usable bounds'):
            driver.crop_bounds(None, 'unused.png')
        with patch.object(driver, 'iter_app_nodes', return_value=[(object(), ())]), \
             patch.object(driver, 'describe', return_value=bad), \
             patch.object(driver.time, 'monotonic', side_effect=[0, 0, 2]), \
             patch.object(driver.time, 'sleep'), self.assertRaisesRegex(SystemExit, 'usable visible bounds'):
            driver.find_node(42, 'Search settings', timeout=1, require_bounds=True)

    def test_open_requires_empty_value_and_real_placeholder_metadata(self):
        rows = [node('Settings', 'panel'), node('Search settings', 'entry', True), general()]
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
        text_api = SimpleNamespace(get_character_count=lambda text: 15, get_text=lambda text, start, end: 'language.locale' if end==15 else '')
        atspi = SimpleNamespace(Text=text_api, StateType=SimpleNamespace(FOCUSED=1))
        node = SimpleNamespace(get_state_set=lambda: SimpleNamespace(contains=lambda _: True),
            get_text_iface=lambda: iface, get_name=lambda: 'Search settings',
            get_attributes=lambda: {'placeholder-text': 'Search settings'},
            get_role_name=lambda: 'entry', get_child_count=lambda: 0)
        repository = SimpleNamespace(Atspi=atspi, GLib=SimpleNamespace(Error=RuntimeError))
        with patch.dict('sys.modules', {'gi': SimpleNamespace(require_version=lambda *_: None),
                                       'gi.repository': repository}):
            spec = importlib.util.spec_from_file_location('page_atspi', Path(__file__).with_name('linux-a11y.py'))
            driver = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(driver)
        rows = []
        driver.snapshot(node, rows)
        self.assertEqual(rows[0]['value'], 'language.locale')
        self.assertEqual(rows[0]['text'], 'language.locale')

    def test_static_label_dump_keeps_text_separate_from_name_and_value(self):
        content='Cài đặt › Chung'
        interface=SimpleNamespace(get_text=lambda: 'wrong Accessible signature')
        text_api=SimpleNamespace(get_character_count=lambda obj: len(content),
                                 get_text=lambda obj,start,end: content[start:end])
        atspi=SimpleNamespace(Text=text_api,StateType=SimpleNamespace(FOCUSED=1))
        driver=load_native_driver('label_text_atspi',Path(__file__).with_name('linux-a11y.py'),atspi)
        element=SimpleNamespace(get_state_set=lambda:SimpleNamespace(contains=lambda _:False),
            get_text_iface=lambda:interface,get_name=lambda:'',get_role_name=lambda:'label',
            get_attributes=lambda:None,get_child_count=lambda:0)
        rows=[];driver.snapshot(element,rows)
        self.assertEqual((rows[0]['name'],rows[0]['value'],rows[0]['text']),('','',content))
        atspi.Text.get_character_count=lambda obj:0
        rows=[];driver.snapshot(element,rows)
        self.assertEqual(rows[0]['text'],'')

    def setUp(self):
        self.rows = [node('Settings', 'ControlType.Pane'),
                     node('Search settings', focused=True, value='language.locale'),
                     node('General › Language', 'label'), node('Locale')]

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

    def test_escape_keeps_settings_until_tab_close(self):
        rows = [node('Settings', 'panel'), node('Search settings', 'entry', True), general()]
        rows[1]['placeholder'] = 'Search settings'
        check(rows, 'open')
        with self.assertRaises(AssertionError): check(rows, 'closed')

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
        self.rows.append(node('Cài đặt › Chung', 'label'))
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
