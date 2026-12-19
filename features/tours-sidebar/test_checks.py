"""Unit tests for S47 tours-sidebar native accessibility and lifecycle trace checks."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from checks import STRINGS, check_tree, trace_check

LINUX_ROLES = (
    'panel', 'tool bar', 'push button', 'list', 'list item',
    'label', 'entry', 'page tab list', 'page tab',
)
WINDOWS_ROLES = (
    'ControlType.Group', 'ControlType.ToolBar', 'ControlType.Button',
    'ControlType.List', 'ControlType.ListItem', 'ControlType.Text',
    'ControlType.Edit', 'ControlType.Tab', 'ControlType.TabItem',
)


def build_tree(
    roles,
    *,
    locale='en',
    sidebar_open=True,
    page_open=False,
    row_focused=False,
    page_focused=False,
    stale_icon=False,
    keep_yard_title=False,
    keep_hint=False,
    omit_close_btn=False,
    row_selected=None,
):
    group, toolbar, button, lst, item, text, entry, tablist, tab = roles
    s = STRINGS[locale]
    rows = []

    def add(name, role, parent, **extra):
        row = dict(
            id=len(rows),
            parent=parent,
            name=name,
            role=role,
            focused=False,
            selected=False,
            value=extra.pop('value', ''),
            bounds=extra.pop('bounds', None),
        )
        if text == 'label':
            row['text'] = extra.pop('text', '')
        else:
            extra.pop('text', None)
        row.update(extra)
        rows.append(row)
        return row['id']

    root = add('yard', 'frame', None)
    tb = add(s['title_bar'], group, root)
    add(s['toggle_left'], button, tb)
    if not page_open or keep_yard_title:
        add('' if text == 'label' else '', text, tb, text='yard', value='yard')
    if page_open:
        pages = add(s['pages'], tablist, tb)
        t = add('Cache folder', tab, pages, selected=True)
        if not omit_close_btn:
            add(s['close_tour'], button, t)

    ab = add(s['activity_bar'], toolbar, root, bounds=[0, 36, 48, 564])
    icon_name = s['stale_tours'] if stale_icon else s['tours']
    add(icon_name, button, ab, selected=sidebar_open, bounds=[6, 42, 36, 36])

    if sidebar_open:
        sb = add(s['tours'], group, root, bounds=[48, 36, 256, 564])
        add(s['search'], entry, sb, bounds=[56, 44, 240, 28])
        tl = add(s['tours'], lst, sb, bounds=[56, 80, 240, 500])
        is_sel = page_open if row_selected is None else row_selected
        add('Cache folder', item, tl, selected=is_sel, focused=row_focused, bounds=[56, 84, 240, 44])
        add('Accessibility', item, tl, selected=False, focused=False, bounds=[56, 132, 240, 44])

    body = add('yard' if not page_open else 'Cache folder', 'landmark', root)
    if not page_open or keep_hint:
        add(
            '',
            text,
            body,
            text=s['hint'],
            value=s['hint'],
            bounds=[420, 290, 260, 20],
        )
    if page_open:
        add('Write sample', button, body, focused=page_focused, bounds=[320, 120, 110, 32])
    return rows


class NativeTreeTests(unittest.TestCase):
    def test_all_phases_pass_for_linux_and_windows_roles(self):
        for roles in (LINUX_ROLES, WINDOWS_ROLES):
            check_tree(build_tree(roles, sidebar_open=True, page_open=False), 'fresh', 'en')
            check_tree(build_tree(roles, sidebar_open=True, page_open=True), 'opened', 'en')
            check_tree(build_tree(roles, sidebar_open=True, page_open=False), 'closed', 'en')
            check_tree(
                build_tree(roles, sidebar_open=True, page_open=False, row_focused=True),
                'row-focused',
                'en',
            )
            check_tree(
                build_tree(roles, sidebar_open=True, page_open=True, row_focused=False, page_focused=True),
                'entered',
                'en',
            )
            check_tree(build_tree(roles, sidebar_open=False, page_open=True), 'variable', 'en')
            check_tree(build_tree(roles, locale='vi', sidebar_open=True, page_open=False), 'vi', 'vi')
            check_tree(build_tree(roles, locale='en', sidebar_open=True, page_open=False), 'restored-en', 'en')

    def test_negative_cases_fail(self):
        for roles in (LINUX_ROLES, WINDOWS_ROLES):
            # Opening a page without hiding plain "yard" title fails.
            with self.assertRaises(AssertionError):
                check_tree(build_tree(roles, page_open=True, keep_yard_title=True), 'opened', 'en')
            # Opening a page without close button fails.
            with self.assertRaises(AssertionError):
                check_tree(build_tree(roles, page_open=True, omit_close_btn=True), 'opened', 'en')
            # Opening a page without selecting row fails.
            with self.assertRaises(AssertionError):
                check_tree(build_tree(roles, page_open=True, row_selected=False), 'opened', 'en')
            # Enter leaving focus on the row fails.
            with self.assertRaises(AssertionError):
                check_tree(
                    build_tree(roles, page_open=True, row_focused=True, page_focused=False),
                    'entered',
                    'en',
                )
            # Variable mode leaving Tours side bar open fails.
            with self.assertRaises(AssertionError):
                check_tree(build_tree(roles, sidebar_open=True, page_open=True), 'variable', 'en')
            # Runtime vi switch leaving stale English Activity Bar icon fails.
            with self.assertRaises(AssertionError):
                check_tree(build_tree(roles, locale='vi', stale_icon=True), 'vi', 'vi')
            # Fresh state keeping a stale Pages tab strip fails.
            bad_fresh = build_tree(roles, sidebar_open=True, page_open=False)
            bad_fresh.append(dict(id=99, parent=1, name='Pages', role=roles[7], focused=False, selected=False, text='', value='', bounds=None))
            with self.assertRaises(AssertionError):
                check_tree(bad_fresh, 'fresh', 'en')


class TraceTests(unittest.TestCase):
    def _write_trace(self, tmp, entries):
        path = Path(tmp) / 'home/logs/lifecycle.jsonl'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('\n'.join(json.dumps(e) for e in entries) + '\n', encoding='utf-8')

    def test_valid_traces_pass(self):
        cases = {
            'fresh': [
                dict(kind='group-start', id=1, name='tour-list-view', fields={}),
            ],
            'open': [
                dict(kind='group-start', id=1, name='tour-list-view', fields={}),
                dict(kind='group-start', id=2, name='tour-open', fields={'tour': 'cache_tour', 'via': 'list'}),
                dict(kind='group-start', id=3, name='page-open', fields={'page': 'tour:cache_tour'}),
                dict(kind='group-start', id=4, name='page-close', fields={'page': 'tour:cache_tour'}),
                dict(kind='line', group=4, level='DEBUG', message='root shown', fields={}),
            ],
            'enter': [
                dict(kind='group-start', id=1, name='tour-list-view', fields={}),
                dict(kind='group-start', id=2, name='tour-open', fields={'tour': 'cache_tour', 'via': 'list'}),
                dict(kind='group-start', id=3, name='page-open', fields={'page': 'tour:cache_tour'}),
            ],
            'variable': [
                dict(kind='group-start', id=1, name='tour-open', fields={'tour': 'cache_tour', 'via': 'variable'}),
                dict(kind='group-start', id=2, name='page-open', fields={'page': 'tour:cache_tour'}),
            ],
            'vi': [
                dict(kind='group-start', id=1, name='tour-list-view', fields={}),
                dict(kind='group-start', id=2, name='locale-apply', fields={'status': 'matched'}),
                dict(kind='line', group=2, level='INFO', message='applied', fields={}),
                dict(kind='group-start', id=3, name='locale-apply', fields={'status': 'matched'}),
                dict(kind='line', group=3, level='INFO', message='applied', fields={}),
            ],
        }
        for slug, entries in cases.items():
            with tempfile.TemporaryDirectory() as tmp:
                self._write_trace(tmp, entries)
                trace_check(tmp, slug)

    def test_variable_with_mounted_tour_list_view_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_trace(tmp, [
                dict(kind='group-start', id=1, name='tour-list-view', fields={}),
                dict(kind='group-start', id=2, name='tour-open', fields={'tour': 'cache_tour', 'via': 'variable'}),
                dict(kind='group-start', id=3, name='page-open', fields={'page': 'tour:cache_tour'}),
            ])
            with self.assertRaises(AssertionError):
                trace_check(tmp, 'variable')

    def test_open_without_root_shown_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_trace(tmp, [
                dict(kind='group-start', id=1, name='tour-list-view', fields={}),
                dict(kind='group-start', id=2, name='tour-open', fields={'tour': 'cache_tour', 'via': 'list'}),
                dict(kind='group-start', id=3, name='page-open', fields={'page': 'tour:cache_tour'}),
                dict(kind='group-start', id=4, name='page-close', fields={'page': 'tour:cache_tour'}),
            ])
            with self.assertRaises(AssertionError):
                trace_check(tmp, 'open')


if __name__ == '__main__':
    unittest.main()
