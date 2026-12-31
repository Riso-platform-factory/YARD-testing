"""Reject the reveal regressions even when the final row looks plausible."""
import importlib.util
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('reveal_checks', Path(__file__).with_name('reveal-checks.py'))
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


def trace(message, indices):
    return [dict(kind='group-start', id=1, name='app-running')] + [
        dict(kind='line', group=1, level='TRACE', message=message,
             fields=dict(index=index, reveal='Nearest')) for index in indices]


class RevealCheckpoints(unittest.TestCase):
    def test_single_table_exact_opening_sequence(self):
        records = trace('', [])
        key = dict(kind='group-start', name='table-activate', fields=dict(column=0, via='key'))
        click = dict(key, fields=dict(column=0, via='click'))
        def caption(active, opened=''):
            return (f'Single selection\n{opened} · 1 selected · Active row: Record {active}\n'
                    'Multiple selection\n0 selected · Active row: Record 1')
        selected = caption(3)
        entered = caption(3, 'Opened Record 3 with Enter')
        double = caption(4, 'Opened Record 4 with a double click')
        single = caption(5, 'Opened Record 4 with a double click')
        checks.selection_checkpoint('selected', selected, records)
        checks.selection_checkpoint('enter', entered, records + [key])
        checks.selection_checkpoint('double', double, records + [key, click])
        checks.selection_checkpoint('single', single, records + [key, click])
        for stage, text, groups in [
            ('selected', selected, [click]), ('enter', entered, [click]),
            ('enter', selected + entered, [key]), ('enter', entered.replace('Record 3 with', 'Record 4 with'), [key]),
            ('double', double, [key]), ('double', double, [key, dict(click, fields=dict(column=1, via='click'))]),
            ('single', double, [key, click]), ('single', single, [key, click, click]),
        ]:
            with self.subTest(stage=stage, groups=groups), self.assertRaises(ValueError):
                checks.selection_checkpoint(stage, text, records + groups)

    def test_chat_requires_viewport_and_fresh_follow_transitions(self):
        def follow(value):
            return dict(kind='group-start', name='virtual-list-follow', fields=dict(following=value))
        start = [follow(True)] + trace('', [])
        pause = start + [follow(False)]
        jump = pause + [follow(True)]
        saved = {}
        following = 'Message 23\nLine 4 of Message 26\n27 messages · Following on'
        paused = 'Line 2 of Message 19\nMessage 20\nJump to bottom\n27 messages · Following paused'
        appended = paused.replace('27 messages', '29 messages')
        jumped = 'Message 25\nMessage 28\n29 messages · Following on'
        for stage, text, records in [('following', following, start), ('paused', paused, pause),
                                     ('appended', appended, pause), ('jumped', jumped, jump)]:
            saved[stage] = checks.chat_checkpoint(stage, text, saved, records)
        self.assertEqual(saved['paused']['first'], 19)
        for stage, text, records in [
            ('following', following.replace('26', '25'), start), ('paused', paused, start),
            ('paused', paused.replace('Jump to bottom', ''), pause),
            ('appended', appended.replace('19', '18'), pause), ('appended', paused, pause),
            ('appended', appended, jump), ('jumped', jumped, pause), ('jumped', jumped, start),
            ('jumped', jumped.replace('28', '27'), jump),
        ]:
            with self.subTest(stage=stage, text=text), self.assertRaises(ValueError):
                checks.chat_checkpoint(stage, text, saved, records)

    def test_warnings_scoped_to_running(self):
        for level in ('WARN', 'ERROR'):
            other = dict(kind='line', level=level, group=2)
            records = trace('', []) + [dict(kind='group-start', id=2, name='app-startup'), other]
            self.assertEqual(checks.checked_running_lines(records), [])
            with self.assertRaisesRegex(ValueError, level):
                checks.checked_running_lines(records + [dict(other, group=1)])

    def test_table_first_row_comes_from_body_not_status(self):
        text = 'Record 0 1 2 3\nRecord 3 4 5 6\n100003 rows · 1 selected · Active row: Record 3'
        self.assertEqual(checks.snapshot('data-table', text), dict(rows=100003, active=3, first=0))
        with self.assertRaises(ValueError):
            checks.snapshot('data-table', text.splitlines()[-1])

    def test_insertion_preserves_name_and_view_without_reveal(self):
        saved = dict(before=dict(first=0, reveals=1))
        events = trace('table reveal requested', [3])
        checks.check('data-table', 'inserted', dict(rows=100003, active=3, first=0), saved, events)
        for bad in (dict(rows=100003, active=6, first=0), dict(rows=100003, active=3, first=100002)):
            with self.assertRaises(ValueError):
                checks.check('data-table', 'inserted', bad, saved, events)
        with self.assertRaises(ValueError):
            checks.check('data-table', 'inserted', dict(rows=100003, active=3, first=0),
                         saved, trace('table reveal requested', [3, 6]))

    def test_refocus_checks_active_row_before_down_on_both_systems(self):
        manifest = json.loads((Path(__file__).parents[1] / 'features/data-table/feature.json').read_text())
        name = 'data-table-wide-new-rows'
        for system in ('linux', 'windows'):
            self.assertIn(name, manifest['cases'][system])
        self.assertEqual(manifest['runner'][name]['steps'][-5:], [
            {'checkpoint': 'inserted'}, {'select': 'Record 3'}, {'checkpoint': 'refocused'},
            {'key': 'Down'}, {'checkpoint': 'down'}])
        saved = dict(before=dict(first=0), inserted=dict(reveals=1))
        current = dict(rows=100003, active=3, first=0)
        events = trace('table reveal requested', [3, 6])
        checks.check('data-table', 'refocused', current, saved, events)
        self.assertEqual(current['reveals'], 2)
        for bad in (dict(current, active=4), dict(current, first=1)):
            with self.assertRaises(ValueError):
                checks.check('data-table', 'refocused', bad, saved, events)
        for indices in ([3], [3, 7], [3, 6, 6]):
            with self.assertRaises(ValueError):
                checks.check('data-table', 'refocused', current, saved, trace('table reveal requested', indices))

    def test_down_requires_exactly_one_new_table_reveal(self):
        saved = dict(before=dict(first=0), inserted=dict(reveals=1), refocused=dict(reveals=2))
        current = dict(rows=100003, active=4, first=0)
        checks.check('data-table', 'down', current, saved,
                     trace('table reveal requested', [3, 6, 'Some(7)']))
        for indices in ([3, 6], [3, 6, 7, 7], [3, 6, 4]):
            with self.assertRaises(ValueError):
                checks.check('data-table', 'down', current, saved,
                             trace('table reveal requested', indices))

    def test_tree_rejects_top_alignment_and_lost_keys(self):
        saved = dict(before=dict(first=0, visible=0, reveals=1))
        events = trace('tree reveal requested', [0, 1, 2, 3, 4])
        checks.check('tree-view', 'down', dict(first=1, visible=1, end=12), saved, events)
        with self.assertRaises(ValueError):
            checks.check('tree-view', 'down', dict(first=4, end=15), saved, events)
        with self.assertRaises(ValueError):
            checks.check('tree-view', 'down', dict(first=1, visible=4), saved, events)
        with self.assertRaises(ValueError):
            checks.check('tree-view', 'down', dict(first=0), saved,
                         trace('tree reveal requested', [0, 1, 2, 4]))

    def test_tree_warn_and_error_only_fail_in_app_running(self):
        events = trace('tree reveal requested', [0])
        events.append(dict(kind='group-start', id=2, name='app-startup'))
        for level in ('WARN', 'ERROR'):
            line = dict(kind='line', group=2, level=level)
            checks.check('tree-view', 'before', dict(first=0), {}, events + [line])
            with self.assertRaisesRegex(ValueError, 'WARN/ERROR'):
                checks.check('tree-view', 'before', dict(first=0), {}, events + [dict(line, group=1)])

    def test_windows_tree_first_row_with_ocr_chevrons_and_joined_numbers(self):
        for row, expected in [('» Workspace 1', 0), ('v Folder1', 1), ('« Subfolder1', 2), ('^ Nested folder1', 3)]:
            text = f'{row}\nFile 4\nVisible 100000 - Active depth 0 - Built 0..10'
            self.assertEqual(checks.snapshot('tree-view', text)['visible'], expected)

    def test_reveals_outside_running_group_are_not_evidence(self):
        events = trace('tree reveal requested', [0])
        events[0]['name'] = 'tree-view-tour-init'
        self.assertEqual(checks.reveal_events(events, 'tree reveal requested'), [])
        with self.assertRaises(ValueError):
            checks.check('tree-view', 'before', dict(first=0), {}, events)

    def test_virtual_list_minimal_scroll_and_up_range(self):
        saved = dict(down=dict(first=2, end=5))
        checks.check('virtual-list', 'down', dict(rows=100000, active=4, first=2, end=5), {}, [])
        checks.check('virtual-list', 'up', dict(rows=100000, active=3, first=2, end=5), saved, [])
        for bad in (dict(rows=100000, active=4, first=4, end=7),
                    dict(rows=100000, active=3, first=2, end=6)):
            with self.assertRaises(ValueError):
                checks.check('virtual-list', 'up', bad, saved, [])

    def test_captions_require_complete_status(self):
        self.assertEqual(checks.snapshot('virtual-list', '100000 rows · Active 4 · Built 2..5'),
                         dict(rows=100000, active=4, first=2, end=5))
        with self.assertRaises(ValueError):
            checks.snapshot('tree-view', 'Visible 10 · Active depth 0 · Built 0..5')
        self.assertEqual(checks.snapshot('tree-view', 'v Workspace 1\nFolder 1\nVisible 100000 · Active depth 0 · Built 0..12'),
                         dict(first=0, end=12, visible=0))


if __name__ == '__main__':
    unittest.main()
