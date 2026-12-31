"""Selection must preserve the actual viewport and copy every byte."""
import json
from pathlib import Path
import re
import unittest

from checks import check_caret_blink, selection_checkpoint

FEATURE = Path(__file__).resolve().parent


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            dict(kind='group-start', name='app-running', id=1),
            dict(kind='group-start', name='text-area-tour-load', id=2, fields=dict(sample='lines')),
            dict(kind='line', group=2, message='loading', fields=dict(text_len=102437)),
        ]
        self.saved = {}

    def observe(self, stage, n, copied=None):
        lines = f'Line {n}: the quick brown fox\nLine {n + 1}: the quick brown fox'
        self.saved[stage] = selection_checkpoint(stage, lines, self.saved, self.records, copied)

    def test_first_line_stays_only_through_select_all(self):
        self.observe('loaded', 1)
        with self.assertRaises(ValueError):
            self.observe('scrolled', 1)
        self.observe('scrolled', 61)
        for first, size in [(62, 102437), (1845, 102437), (61, 102436), (61, 102438)]:
            with self.subTest(first=first, copied=size), self.assertRaises(ValueError):
                self.observe('selected', first, size)
        self.observe('selected', 61, 102437)
        for first in [61, 1200, 1851]:
            with self.subTest(first=first), self.assertRaises(ValueError):
                self.observe('right', first)
        self.observe('right', 1845)
        with self.assertRaises(ValueError):
            selection_checkpoint('loaded', 'Write something', {}, self.records)

    def test_drag_needs_both_visual_motion_and_increasing_offsets(self):
        self.observe('top', 1)
        event = dict(kind='line', level='TRACE', target='yard_ui::text_area',
                     group=1, message='text area drag scroll')
        self.records.extend([dict(event, fields=dict(scroll_y=10)),
                             dict(event, fields=dict(scroll_y=20), group=2)])
        with self.assertRaises(ValueError):
            self.observe('dragged', 15)
        self.records.append(dict(event, fields=dict(scroll_y=30)))
        with self.assertRaises(ValueError):
            self.observe('dragged', 1)
        self.observe('dragged', 15)

    def test_clipped_first_letter_still_fails_checkpoint(self):
        with self.assertRaises(ValueError):
            selection_checkpoint('loaded', '-ine 1: the quick brown fox', {}, self.records)


class CaretBlinkTests(unittest.TestCase):
    @staticmethod
    def blink(on, *, level='TRACE', target='yard_ui::text_input::blink', message='caret blink'):
        return dict(kind='line', level=level, target=target, message=message, fields=dict(on=on))

    def test_none_phase_ignores_earlier_and_unrelated_lines(self):
        rows = [
            self.blink(False),
            self.blink(True, level='DEBUG'),
            self.blink(True, target='yard_ui::text_area'),
            self.blink(True, message='text area caret blink'),
        ]
        self.assertIn('no caret blink', check_caret_blink(rows, 1, 'none'))
        rows.append(self.blink(False))
        with self.assertRaises(ValueError):
            check_caret_blink(rows, 1, 'none')

    def test_alternating_phase_requires_three_boolean_alternating_lines(self):
        rows = [self.blink(False), self.blink(True), self.blink(False)]
        self.assertIn('3 alternating', check_caret_blink(rows, 0, 'alternating'))
        with self.assertRaises(ValueError):
            check_caret_blink(rows[:2], 0, 'alternating')
        with self.assertRaises(ValueError):
            check_caret_blink([self.blink(False), self.blink(False), self.blink(True)], 0, 'alternating')
        with self.assertRaises(ValueError):
            check_caret_blink([self.blink('false'), self.blink('true'), self.blink('false')], 0, 'alternating')
        with self.assertRaises(ValueError):
            check_caret_blink(rows, 1, 'alternating')


class ManifestAndScriptTests(unittest.TestCase):
    def test_manifest_lists_caret_case_and_blink_target(self):
        manifest = json.loads((FEATURE / 'feature.json').read_text(encoding='utf-8'))
        for system in ('linux', 'windows'):
            self.assertIn('ta-caret-blink', manifest['cases'][system])
        self.assertIn('yard_ui::text_area', manifest['lifecycle_trace_targets'])
        self.assertIn('yard_ui::text_input::blink', manifest['lifecycle_trace_targets'])
        self.assertNotIn('yard_ui', manifest['lifecycle_trace_targets'])

    def test_every_text_area_edit_check_requests_trace_level(self):
        for name in ('linux.sh', 'windows.ps1'):
            text = (FEATURE / name).read_text(encoding='utf-8-sig')
            matches = re.findall(r'(?im)^\s*trace\s+text-area-edit\b.*$', text)
            self.assertGreaterEqual(len(matches), 10, name)
            for line in matches:
                self.assertIn('--level TRACE', line, f'{name}: {line}')

    def test_linux_notes_crop_does_not_inset_into_first_letter(self):
        text = (FEATURE / 'linux.sh').read_text(encoding='utf-8')
        self.assertNotIn('--inset 3', text)
