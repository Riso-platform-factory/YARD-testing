"""Wait for complete text from asynchronously updated native accessibility."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class NativeTextRead(unittest.TestCase):
    def load(self):
        repository = SimpleNamespace(Atspi=SimpleNamespace(), GLib=SimpleNamespace(Error=RuntimeError))
        with patch.dict('sys.modules', {'gi': SimpleNamespace(require_version=lambda *_: None),
                                       'gi.repository': repository}):
            spec = importlib.util.spec_from_file_location('kbnav_atspi', Path(__file__).with_name('linux-atspi.py'))
            driver = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(driver)
        return driver

    def test_partial_native_update_is_not_accepted_as_complete_typing(self):
        driver = self.load()
        node = SimpleNamespace(get_name=lambda: 'Command', get_role_name=lambda: 'entry')
        with patch.object(driver, 'iter_app_nodes', return_value=[(node, ())]), \
             patch.object(driver, 'describe', side_effect=[dict(text='Close'), dict(text='Close Page')]), \
             patch.object(driver.time, 'sleep'):
            self.assertEqual(driver.find_control(1, 'Command', expected_text='Close Page')['text'], 'Close Page')

    def test_wrong_query_still_fails_after_bounded_wait(self):
        driver = self.load()
        node = SimpleNamespace(get_name=lambda: 'Command', get_role_name=lambda: 'entry')
        with patch.object(driver, 'iter_app_nodes', return_value=[(node, ())]), \
             patch.object(driver, 'describe', return_value=dict(text='wrong')), \
             patch.object(driver.time, 'sleep'), \
             patch.object(driver.time, 'monotonic', side_effect=[0, 0, 6]):
            with self.assertRaises(SystemExit):
                driver.find_control(1, 'Command', expected_text='Close Page')


if __name__ == '__main__':
    unittest.main()

