"""Selection must preserve the actual viewport and copy every byte."""
import unittest

from checks import selection_checkpoint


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
            with self.assertRaises(ValueError):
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
