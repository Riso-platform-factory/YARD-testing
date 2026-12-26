"""Exercise the AT-SPI protocol driver without starting an application."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from checks import (ObservationError, palette_state, palette_plan, check_palette_scroll)


class PaletteNativeOrder(unittest.TestCase):
    def rows(self, system='linux', start=0, selection=0, labels=None):
        labels = labels or ['Open alpha', 'Close beta', 'Refresh gamma', 'Zoom delta', 'Find echo']
        roles = ('dialog', 'entry', 'list box', 'list item') if system == 'linux' else (
            'Window', 'Edit', 'List', 'ListItem')
        rows = [dict(id=0, parent=None, name='Command palette', role=roles[0]),
                dict(id=1, parent=0, name='Command', role=roles[1]),
                dict(id=2, parent=0, name='', role=roles[2], bounds=[0, 100, 300, 40])]
        for index, label in enumerate(labels):
            rows.append(dict(id=index + 3, native_id=f'option-{index}', parent=2,
                name=label, role=roles[3], position=index + 1, size=len(labels),
                selected=index == selection, focused=index == selection,
                bounds=[0, 100 + (index - start) * 20, 300, 20]
                if start <= index < start + 2 else [0, 0, 0, 0]))
        return rows

    def test_native_order_and_scroll_filter_clear_on_both_platforms(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                initial = self.rows(system)
                self.assertEqual(palette_plan(system, initial),
                                 dict(down=2, target='Refresh gamma', filter='Refresh'))
                check_palette_scroll(system, 'scrolled', self.rows(system, start=1, selection=2), initial)
                check_palette_scroll(system, 'filtered', self.rows(system, labels=['Refresh gamma']), initial)
                check_palette_scroll(system, 'cleared', initial, initial)

    def test_f1_drawn_rows_before_offscreen_rows_fails_without_sorting(self):
        for system in ('linux', 'windows'):
            rows = self.rows(system, start=1, selection=2)
            reordered = rows[:3] + rows[4:6] + rows[3:4] + rows[6:]
            with self.subTest(system=system), self.assertRaisesRegex(ObservationError, 'child order'):
                palette_state(system, reordered)

    def test_run_r6_wrong_positions_and_missing_container_size_still_fail(self):
        for system in ('linux', 'windows'):
            for defect in ('position', 'size', 'both'):
                rows = self.rows(system)
                for row in rows[3:]:
                    if defect in ('position', 'both'):
                        row['position'] += 1
                    if defect in ('size', 'both'):
                        row['size'] = None if system == 'linux' else 0
                # Correct sibling order cannot excuse invalid published metadata.
                with self.subTest(system=system, defect=defect), self.assertRaisesRegex(
                        ObservationError, 'result position/size metadata'):
                    palette_state(system, rows)

    def test_duplicates_input_owned_options_and_wrong_selection_fail(self):
        for failure in ('duplicate', 'input', 'nested-input', 'two-selected', 'no-focus', 'no-position', 'size'):
            rows = self.rows()
            if failure == 'duplicate':
                rows[4]['native_id'] = rows[3]['native_id']
            elif failure in ('input', 'nested-input'):
                rows[3]['parent'] = 1
                if failure == 'nested-input':
                    rows.append(dict(id=8, parent=1, name='', role='panel'))
                    rows[3]['parent'] = 8
            elif failure == 'two-selected':
                rows[4]['selected'] = True
            elif failure == 'no-focus':
                rows[3]['focused'] = False
            elif failure == 'no-position':
                del rows[3]['position']
            else:
                rows[3]['size'] = 99
            with self.subTest(failure=failure), self.assertRaises(ObservationError):
                palette_state('linux', rows)

    def test_identical_labels_with_distinct_native_identities_are_not_duplicates(self):
        rows = self.rows(labels=['Same label', 'Same label', 'Other command'])
        self.assertEqual(len(palette_state('linux', rows)[0]), 3)

    def test_missing_scroll_fixture_is_explicit_and_never_passes(self):
        for rows in (self.rows(labels=['Open alpha']), self.rows()):
            if len(rows) > 4:
                for row in rows[3:]:
                    row['bounds'] = [0, 0, 0, 0]
            with self.assertRaisesRegex(ObservationError, 'Cannot prove scrolling'):
                palette_plan('linux', rows)

    def test_bounds_must_intersect_viewport_and_match_visual_order(self):
        rows = self.rows()
        rows[4]['bounds'][1] = 80  # Entirely above the viewport, including its bottom edge.
        self.assertEqual(palette_plan('linux', rows)['down'], 1)
        rows = self.rows()
        rows[3]['bounds'][1], rows[4]['bounds'][1] = 120, 100
        with self.assertRaisesRegex(ObservationError, 'top-to-bottom'):
            palette_state('linux', rows)

    def test_navigation_filter_and_clear_must_really_change_state(self):
        initial = self.rows()
        for phase, rows in (
            ('scrolled', initial),
            ('scrolled', self.rows(start=0, selection=2)),
            ('filtered', initial),
            ('filtered', self.rows(labels=['Other command'])),
            ('cleared', self.rows(labels=['Refresh gamma'])),
            ('cleared', self.rows(selection=1)),
        ):
            with self.subTest(phase=phase, rows=rows), self.assertRaises(ObservationError):
                check_palette_scroll('linux', phase, rows, initial)

    def test_windows_native_uia_reader_disambiguates_colliding_control_names(self):
        # Run 50470790493 regression: S47 added a Title Bar Button named
        # "Toggle Left Side Bar" ahead of the Command palette ListItem of the
        # same name. Name-only FindFirst read PositionInSet=0/SizeOfSet=0 from
        # the Title Bar Button.
        here = Path(__file__).resolve().parent
        cs = (here / 'NativeUiaProperties.cs').read_text(encoding='utf-8')
        ps = (here / 'windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('const int RuntimeId = 30000;', cs)
        self.assertIn('const int ControlType = 30003;', cs)
        self.assertIn('ReadForElement(', cs)
        self.assertIn('window.FindAll(Descendants,', cs)
        self.assertNotIn('window.FindFirst(Descendants,', cs)
        self.assertIn('[NativeUiaProperties]::ReadForElement(', ps)
        self.assertNotIn('[NativeUiaProperties]::Read(', ps)

        # Palette containing "Toggle Left Side Bar" alongside a Title Bar Button
        # of the same name passes when the ListItem's own metadata is read.
        rows = [
            dict(id=0, parent=None, name='yard', role='Window'),
            dict(id=1, parent=0, name='Title Bar', role='Group'),
            dict(id=2, parent=1, name='Toggle Left Side Bar', role='Button', selected=None, focused=False),
            dict(id=3, parent=0, name='Command palette', role='Window'),
            dict(id=4, parent=3, name='Command', role='Edit'),
            dict(id=5, parent=3, name='', role='List', bounds=[0, 100, 300, 40]),
        ]
        labels = ['Close Page', 'Toggle Left Side Bar', 'Tours: Open Accessibility']
        for idx, label in enumerate(labels):
            rows.append(dict(
                id=6 + idx, native_id=f'42,1,4,{idx}', parent=5, name=label, role='ListItem',
                position=idx + 1, size=len(labels), selected=idx == 0, focused=idx == 0,
                bounds=[0, 100 + idx * 20, 300, 20] if idx < 2 else [0, 0, 0, 0],
            ))
        self.assertEqual(palette_plan('windows', rows)['target'], 'Tours: Open Accessibility')
        rows[7]['position'] = rows[7]['size'] = 0
        with self.assertRaisesRegex(ObservationError, 'result position/size metadata'):
            palette_state('windows', rows)


class TextProtocol(unittest.TestCase):
    def test_palette_allows_active_descendant_focus_but_rejects_duplicate_selection(self):
        driver = self.load()
        rows = [dict(id=0, parent=None, name='Command palette', role='dialog', focused=False, selected=False),
                dict(id=1, parent=0, name='Command', role='entry', focused=False, selected=False),
                dict(id=2, parent=1, name='First', role='list item', focused=True, selected=True),
                dict(id=3, parent=1, name='Second', role='list item', focused=False, selected=False)]
        driver.check('linux', 'palette', rows)
        rows[2]['parent'] = rows[3]['parent'] = 0
        driver.check('linux', 'palette', rows)  # Active descendant can belong to a sibling listbox.
        rows.append(dict(id=4, parent=0, name='First', role='list item', focused=False, selected=True))
        with self.assertRaisesRegex(driver.ObservationError, 'one selection'):
            driver.check('linux', 'palette', rows)

    def test_error_toast_is_removed_before_showing_information(self):
        driver = self.load()
        events = []
        with patch.object(driver, 'invoke', side_effect=lambda pid, name: events.append(name)), \
             patch.object(driver, 'key'), \
             patch.object(driver, 'observe', return_value=([], [])), \
             patch.object(driver, 'check'):
            driver.dialogs_and_alerts(123)
        self.assertLess(events.index('Show error toast'), events.index('Dismiss'))
        self.assertLess(events.index('Dismiss'), events.index('Show info toast'))

    def test_dismiss_observation_rejects_a_remaining_error_toast(self):
        driver = self.load()
        with self.assertRaises(driver.ObservationError):
            driver.check('linux', 'error-toast-closed', [dict(name='Error from the tour')])
        driver.check('linux', 'error-toast-closed', [])

    def load(self):
        repository = SimpleNamespace(GLib=SimpleNamespace(Error=RuntimeError))
        with patch.dict('sys.modules', {'pyatspi': SimpleNamespace(),
                                       'gi': SimpleNamespace(repository=repository), 'gi.repository': repository}):
            spec = importlib.util.spec_from_file_location('atspi_driver', Path(__file__).with_name('linux-atspi.py'))
            driver = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(driver)
        return driver

    def run_protocol(self, clipboard=None, editable=True, phase='text-editable', failure=None):
        driver = self.load()
        calls = []
        # pyatspi Text has a read-only caretOffset property and getNSelections
        # method. It has neither getCaretOffset nor an nSelections property.
        class TextDouble:
            value = ''
            _caret = 0
            _selection_count = 0

            @property
            def caretOffset(self):
                return self._caret

        text = TextDouble()
        text.getNSelections = lambda: 0 if failure == 'selection-count' else text._selection_count
        text.getText = lambda *_: 'wrong' if failure == 'text' else text.value
        text.getSelection = lambda *_: (0, 2) if failure == 'selection-read' else (1, 3)
        def selection(*args):
            calls.append(('selection', args))
            text._caret = 2 if failure == 'selection-caret' else 3
            return failure != 'selection-write'
        def insert(*args):
            calls.append(('insert', args))
            if failure in ('unsupported', 'unsupported-changed'):
                if failure == 'unsupported-changed':
                    text.value = 'yarXd'
                raise driver.GLib.Error('atspi_error: editing operation is not supported (1)')
            if failure == 'other-error':
                raise driver.GLib.Error('atspi_error: editing operation is not supported (2)')
            if failure == 'wrong-insertion':
                return True
            text.value = 'yarXd'
            return failure != 'insert'
        def set_contents(value):
            calls.append(('set-value', value))
            text.value = value
            return failure != 'set-value'
        def key(shortcut):
            calls.append(('key', shortcut))
            if shortcut == 'shift+Left':
                text._selection_count = 1
            if shortcut == 'End':
                text._caret = len(text.value)
        def run(command, **kwargs):
            if command[:2] == ['xdotool', 'type']:
                text.value = command[-1]
                text._caret = 0 if failure == 'caret' else len(text.value)
            return SimpleNamespace(stdout=text.value if clipboard is None else clipboard)
        text.setSelection = selection
        text.insertText = insert
        text.setTextContents = set_contents
        interfaces = ['Accessible'] + ([] if failure == 'missing-text' else ['Text'])
        if editable:
            interfaces.append('EditableText')
        def query_editable():
            self.assertTrue(editable, 'The absent EditableText interface must not be queried')
            return text
        element = SimpleNamespace(get_interfaces=lambda: interfaces,
            queryComponent=lambda: SimpleNamespace(grabFocus=lambda: True),
            queryText=lambda: text, queryEditableText=query_editable, clearCache=lambda: None)
        rows = [dict(id=0, name='Name', role='entry')]
        previous = Path.cwd()
        with tempfile.TemporaryDirectory() as temporary:
            try:
                os.chdir(temporary)
                with patch.object(driver, 'observe', return_value=(rows, [element])), \
                     patch.object(driver, 'key', side_effect=key), \
                     patch.object(driver.subprocess, 'run', side_effect=run), \
                     patch.object(driver.time, 'sleep'), \
                     patch.object(driver.time, 'monotonic', side_effect=iter(range(100))):
                    if phase == 'set-value':
                        driver.set_value(123)
                    else:
                        driver.text_editable(123)
                result = json.loads(Path(f'{phase}-result.json').read_text(encoding="utf-8-sig"))
            finally:
                os.chdir(previous)
        return calls, result

    def test_clipboard_read_waits_for_selection_owner_without_repeating_copy(self):
        driver = self.load()
        failure = driver.subprocess.CalledProcessError(1, 'xclip', stderr='target unavailable')
        with patch.object(driver.subprocess, 'run', side_effect=[
                failure, SimpleNamespace(stdout='yard')]) as run, \
             patch.object(driver.time, 'sleep'):
            self.assertEqual(driver.copied_value('yard'), 'yard')
            self.assertEqual(run.call_count, 2)
        with patch.object(driver.subprocess, 'run', return_value=SimpleNamespace(stdout='wrong')), \
             patch.object(driver.time, 'sleep'), \
             patch.object(driver.time, 'monotonic', side_effect=[0, 0, 6]):
            with self.assertRaises(ObservationError):
                driver.copied_value('yard')

    def test_selection_and_insert_use_required_offsets_and_keyboard_seed(self):
        calls, result = self.run_protocol()
        self.assertTrue(result['insertion_verified'])
        self.assertEqual(result['known_defects'], [])
        self.assertIn(('selection', (0, 1, 3)), calls)
        self.assertIn(('insert', (3, 'X', 1)), calls)
        self.assertLess(calls.index(('key', 'shift+Left')), calls.index(('selection', (0, 1, 3))))
        self.assertLess(calls.index(('selection', (0, 1, 3))), calls.index(('insert', (3, 'X', 1))))

    def test_only_unsupported_insert_is_a_known_gap(self):
        _, result = self.run_protocol(failure='unsupported')
        self.assertTrue(result['editable_text_available'])
        self.assertFalse(result['insertion_verified'])
        self.assertEqual(result['known_defects'], ['YARD#83'])
        self.assertEqual(result['unavailable_operations'], ['InsertText'])
        self.assertNotIn('inserted_text', result)
        self.assertEqual(result['final_text'], 'yard')
        self.assertEqual(result['application_value'], 'yard')
        with self.assertRaisesRegex(RuntimeError, r'not supported \(2\)'):
            self.run_protocol(failure='other-error')
        with self.assertRaisesRegex(ObservationError, 'Unsupported InsertText changed the text'):
            self.run_protocol(failure='unsupported-changed', clipboard='yard')
        with self.assertRaisesRegex(ObservationError, 'Application value differs'):
            self.run_protocol(failure='unsupported', clipboard='yarXd')
        with self.assertRaisesRegex(ObservationError, 'InsertText result differs'):
            self.run_protocol(failure='wrong-insertion')

    def test_independent_application_value_mismatch_fails(self):
        with self.assertRaisesRegex(Exception, 'Application value differs'):
            self.run_protocol(clipboard='yard')

    def test_missing_editable_text_keeps_text_checks_and_records_issue_83(self):
        for phase in ('set-value', 'text-editable'):
            with self.subTest(phase=phase):
                calls, result = self.run_protocol(editable=False, phase=phase)
                self.assertIn(('selection', (0, 1, 3)), calls)
                self.assertEqual(result['known_defects'], ['YARD#83'])
                self.assertEqual(result['unavailable_operations'], ['SetTextContents', 'InsertText'])
                self.assertFalse(result['set_value_verified'])
                self.assertFalse(result['insertion_verified'])
                self.assertNotIn('inserted_text', result)
                self.assertEqual(result['selection'], [1, 3])
                self.assertEqual(result['selection_caret'], 3)
                self.assertEqual(result['final_text'], result['application_value'])
                self.assertFalse(any(call[0] in ('insert', 'set-value') for call in calls))

    def test_report_keeps_known_defect_visible_without_clearing_other_failures(self):
        spec = importlib.util.spec_from_file_location('a11y_report', Path(__file__).with_name('report.py'))
        report_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report_module)
        names = ['dump-and-errors', 'set-value', 'text-editable']
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in names:
                (root / name / 'home/logs').mkdir(parents=True)
                (root / name / 'home/logs/yard.log').write_text('')
                if name != 'dump-and-errors':
                    (root / name / 'checks.txt').write_text('Known issue YARD#83: EditableText absent; InsertText unavailable.\n')
                    (root / name / f'{name}-result.json').write_text('{}')
            report = SimpleNamespace(ROOT=root, read_case=lambda name, _: dict(
                case=name, status='FAIL' if name == 'text-editable' else 'PASS', detail='', evidence=[]))
            rows = {row['case']: row for row in report_module.rows(report, dict(cases={'linux': names}), 'linux')}
            self.assertEqual(rows['text-editable']['status'], 'FAIL')
            self.assertEqual(rows['set-value']['status'], 'PASS')
            for name in ('set-value', 'text-editable'):
                self.assertIn('YARD#83', rows[name]['detail'])
                self.assertIn('InsertText unavailable', rows[name]['detail'])
                self.assertIn(f'{name}/{name}-result.json', rows[name]['evidence'])

    def test_known_defect_never_excuses_missing_or_broken_text(self):
        for phase in ('set-value', 'text-editable'):
            for failure in ('missing-text', 'text', 'caret', 'selection-count', 'selection-write', 'selection-read', 'selection-caret'):
                with self.subTest(phase=phase, failure=failure), self.assertRaises(ObservationError):
                    self.run_protocol(editable=False, phase=phase, failure=failure)

    def test_available_editable_text_operations_remain_required(self):
        calls, result = self.run_protocol(phase='set-value')
        self.assertTrue(result['set_value_verified'])
        self.assertIn(('set-value', self.load().SAMPLE), calls)
        for phase, failure in (('set-value', 'set-value'), ('text-editable', 'insert')):
            with self.subTest(phase=phase), self.assertRaises(ObservationError):
                self.run_protocol(phase=phase, failure=failure)


if __name__ == '__main__':
    unittest.main()
