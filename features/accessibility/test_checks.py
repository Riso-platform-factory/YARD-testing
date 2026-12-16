"""Exercise the AT-SPI protocol driver without starting an application."""
import importlib.util
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class TextProtocol(unittest.TestCase):
    def load(self):
        repository = SimpleNamespace(GLib=SimpleNamespace(Error=RuntimeError))
        with patch.dict('sys.modules', {'pyatspi': SimpleNamespace(),
                                       'gi': SimpleNamespace(repository=repository), 'gi.repository': repository}):
            spec = importlib.util.spec_from_file_location('atspi_driver', Path(__file__).with_name('linux-atspi.py'))
            driver = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(driver)
        return driver

    def run_protocol(self, clipboard='yarXd'):
        driver = self.load()
        calls = []
        text = SimpleNamespace(value='yard', caretOffset=4, nSelections=1)
        text.getText = lambda *_: text.value
        text.getSelection = lambda *_: (1, 3)
        def selection(*args):
            calls.append(('selection', args))
            text.caretOffset = 3
            return True
        def insert(*args):
            calls.append(('insert', args))
            text.value = 'yarXd'
            return True
        text.setSelection = selection
        text.insertText = insert
        element = SimpleNamespace(get_interfaces=lambda: ['Accessible', 'Text', 'EditableText'],
            queryComponent=lambda: SimpleNamespace(grabFocus=lambda: True),
            queryText=lambda: text, queryEditableText=lambda: text, clearCache=lambda: None)
        rows = [dict(id=0, name='Name', role='entry')]
        previous = Path.cwd()
        with tempfile.TemporaryDirectory() as temporary:
            try:
                os.chdir(temporary)
                with patch.object(driver, 'observe', return_value=(rows, [element])), \
                     patch.object(driver, 'key', side_effect=lambda key: calls.append(('key', key))), \
                     patch.object(driver.subprocess, 'run', return_value=SimpleNamespace(stdout=clipboard)):
                    driver.text_editable(123)
            finally:
                os.chdir(previous)
        return calls

    def test_selection_and_insert_use_required_offsets_and_keyboard_seed(self):
        calls = self.run_protocol()
        self.assertIn(('selection', (0, 1, 3)), calls)
        self.assertIn(('insert', (3, 'X', 1)), calls)
        self.assertLess(calls.index(('key', 'shift+Left')), calls.index(('selection', (0, 1, 3))))
        self.assertLess(calls.index(('selection', (0, 1, 3))), calls.index(('insert', (3, 'X', 1))))

    def test_independent_application_value_mismatch_fails(self):
        with self.assertRaisesRegex(Exception, 'Application value differs'):
            self.run_protocol(clipboard='yard')


if __name__ == '__main__':
    unittest.main()
