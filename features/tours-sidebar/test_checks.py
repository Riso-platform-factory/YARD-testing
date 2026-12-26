"""Unit tests for S47 tours-sidebar native accessibility and lifecycle trace checks."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from checks import STRINGS, check_tree, trace_check

LINUX_ROLES = (
    'panel', 'tool bar', 'push button', 'toggle button', 'list', 'list item',
    'label', 'entry', 'page tab list', 'page tab',
)
WINDOWS_ROLES = (
    'ControlType.Group', 'ControlType.ToolBar', 'ControlType.Button',
    'ControlType.Button', 'ControlType.List', 'ControlType.ListItem',
    'ControlType.Text', 'ControlType.Edit', 'ControlType.Tab', 'ControlType.TabItem',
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
    icon_role=None,
    icon_pressed=None,
    icon_checked=False,
    icon_toggle_state='__default__',
    omit_linux_toggle_attrs=False,
):
    group, toolbar, button, toggle_button, lst, item, text, entry, tablist, tab = roles
    is_linux = text == 'label'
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
        if is_linux:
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
        add('' if is_linux else '', text, tb, text='yard', value='yard')
    if page_open:
        pages = add(s['pages'], tablist, tb)
        t = add('Cache folder', tab, pages, selected=True)
        if not omit_close_btn:
            add(s['close_tour'], button, t)

    ab = add(s['activity_bar'], toolbar, root, bounds=[0, 36, 48, 564])
    icon_name = s['stale_tours'] if stale_icon else s['tours']
    icon_extra = dict(bounds=[6, 42, 36, 36])
    if is_linux:
        if not omit_linux_toggle_attrs:
            icon_extra['pressed'] = sidebar_open if icon_pressed is None else icon_pressed
            icon_extra['checked'] = icon_checked
    else:
        if icon_toggle_state == '__default__':
            icon_extra['toggle_state'] = 'On' if sidebar_open else 'Off'
        else:
            icon_extra['toggle_state'] = icon_toggle_state
    add(icon_name, icon_role or toggle_button, ab, **icon_extra)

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
        # Linux AT-SPI checked state on toggle button is also accepted when pressed is False.
        check_tree(
            build_tree(LINUX_ROLES, sidebar_open=True, page_open=False, icon_pressed=False, icon_checked=True),
            'fresh',
            'en',
        )

    def test_old_pin_without_toggle_state_fails_open_and_closed(self):
        # Old pin Linux: push button with selected=True/False and no toggle role/state.
        for phase, sidebar_open, page_open in (('fresh', True, False), ('variable', False, True)):
            old_linux = build_tree(
                LINUX_ROLES,
                sidebar_open=sidebar_open,
                page_open=page_open,
                icon_role='push button',
                icon_pressed=False,
                icon_checked=False,
            )
            for row in old_linux:
                if row['name'] == 'Tours' and row['role'] == 'push button':
                    row['selected'] = sidebar_open
            with self.subTest(platform='linux', phase=phase), self.assertRaises(AssertionError):
                check_tree(old_linux, phase, 'en')

            # Old pin Windows: ControlType.Button with no TogglePattern (toggle_state=None).
            old_win = build_tree(
                WINDOWS_ROLES,
                sidebar_open=sidebar_open,
                page_open=page_open,
                icon_toggle_state=None,
            )
            with self.subTest(platform='windows', phase=phase), self.assertRaises(AssertionError):
                check_tree(old_win, phase, 'en')

        # Wrong toggle states also fail on both platforms.
        with self.assertRaises(AssertionError):
            check_tree(build_tree(LINUX_ROLES, sidebar_open=True, icon_pressed=False, icon_checked=False), 'fresh', 'en')
        with self.assertRaises(AssertionError):
            check_tree(build_tree(LINUX_ROLES, sidebar_open=False, page_open=True, icon_pressed=True), 'variable', 'en')
        with self.assertRaises(AssertionError):
            check_tree(build_tree(LINUX_ROLES, sidebar_open=True, omit_linux_toggle_attrs=True), 'fresh', 'en')
        with self.assertRaises(AssertionError):
            check_tree(build_tree(WINDOWS_ROLES, sidebar_open=True, icon_toggle_state='Off'), 'fresh', 'en')
        with self.assertRaises(AssertionError):
            check_tree(build_tree(WINDOWS_ROLES, sidebar_open=False, page_open=True, icon_toggle_state='On'), 'variable', 'en')
        with self.assertRaises(AssertionError):
            check_tree(build_tree(WINDOWS_ROLES, sidebar_open=True, icon_toggle_state='Indeterminate'), 'fresh', 'en')
        with self.assertRaises(AssertionError):
            check_tree(build_tree(WINDOWS_ROLES, sidebar_open=False, page_open=True, icon_toggle_state='Indeterminate'), 'variable', 'en')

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
            bad_fresh.append(dict(id=99, parent=1, name='Pages', role=roles[8], focused=False, selected=False, text='', value='', bounds=None))
            with self.assertRaises(AssertionError):
                check_tree(bad_fresh, 'fresh', 'en')


class TraceTests(unittest.TestCase):
    def _write_trace(self, tmp, entries, yard_log=None):
        logs = Path(tmp) / 'home/logs'
        logs.mkdir(parents=True, exist_ok=True)
        (logs / 'lifecycle.jsonl').write_text(
            '\n'.join(json.dumps(e) for e in entries) + '\n',
            encoding='utf-8',
        )
        if yard_log is not None:
            (logs / 'yard.log').write_text(yard_log, encoding='utf-8')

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
                dict(kind='line', group=4, level='DEBUG', target='yard_shell', message='root shown', fields={}),
            ],
            'enter': [
                dict(kind='group-start', id=1, name='tour-list-view', fields={}),
                dict(kind='group-start', id=2, name='tour-open', fields={'tour': 'cache_tour', 'via': 'list'}),
                dict(kind='group-start', id=3, name='page-open', fields={'page': 'tour:cache_tour'}),
            ],
            'variable': [
                dict(kind='group-start', id=1, name='tour-open', fields={'tour': 'cache_tour', 'via': 'variable'}),
                dict(kind='group-start', id=2, name='page-select', fields={'page': 'tour:cache_tour', 'via': 'restore'}),
                dict(kind='group-start', id=3, name='cache-tour-init', fields={}),
            ],
            'vi': [
                dict(kind='group-start', id=1, name='tour-list-view', fields={}),
                dict(kind='group-start', id=2, name='locale-apply', fields={'status': 'matched'}),
                dict(kind='line', group=2, level='INFO', target='yard_i18n', message='applied', fields={}),
                dict(kind='group-start', id=3, name='locale-apply', fields={'status': 'matched'}),
                dict(kind='line', group=3, level='INFO', target='yard_i18n', message='applied', fields={}),
            ],
        }
        for slug, entries in cases.items():
            for os_name in ('linux', 'windows'):
                with tempfile.TemporaryDirectory() as tmp:
                    self._write_trace(tmp, entries)
                    trace_check(tmp, slug, os_name=os_name)

    def test_shared_known_and_runner_environment_lines_accepted_and_unknown_fail(self):
        # Linux: known xinput ERROR + runner-only system_events unavailable WARNs pass.
        linux_entries = [
            dict(kind='group-start', id=1, name='app-startup', fields={}),
            dict(kind='line', t=100, group=1, level='ERROR', target='gpui_platform_linux::linux::x11::client',
                 message='Found no xinput mouse pointers.', known='gpui-x11-no-xinput-pointers', fields={}),
            dict(kind='group-start', id=2, name='tour-list-view', fields={}),
            dict(kind='group-start', id=3, name='app-running', fields={}),
            dict(kind='line', t=200, group=3, level='WARN', target='yard_shell::system_events',
                 message='system events: power-source unavailable', fields={}),
            dict(kind='line', t=210, group=3, level='WARN', target='yard_shell::system_events',
                 message='system events: power-saver unavailable', fields={}),
            dict(kind='line', t=220, group=3, level='WARN', target='yard_shell::system_events',
                 message='system events: network unavailable', fields={}),
            dict(kind='line', t=230, group=3, level='WARN', target='yard_shell::system_events',
                 message='system events: display-events unavailable', fields={}),
        ]
        linux_log = (
            '2026-12-19T10:00:00+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n'
            '2026-12-19T10:00:00+00:00 ERROR [gpui_platform_linux::linux::x11::client] Found no xinput mouse pointers.\n'
            '2026-12-19T10:00:00+00:00 WARN  [yard_shell::system_events] system events: power-source unavailable\n'
            '2026-12-19T10:00:00+00:00 WARN  [yard_shell::system_events] system events: power-saver unavailable\n'
            '2026-12-19T10:00:00+00:00 WARN  [yard_shell::system_events] system events: network unavailable\n'
            '2026-12-19T10:00:00+00:00 WARN  [yard_shell::system_events] system events: display-events unavailable\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            self._write_trace(tmp, linux_entries, yard_log=linux_log)
            trace_check(tmp, 'fresh', os_name='linux')
            # Same lines must not be excused on Windows.
            with self.assertRaises(AssertionError):
                trace_check(tmp, 'fresh', os_name='windows')

        # Windows: YARD#2 active-status-after-close ERROR passes after window-close for closed window.
        win_entries = [
            dict(kind='group-start', id=1, name='tour-open', fields={'tour': 'cache_tour', 'via': 'variable'}),
            dict(kind='group-start', id=2, name='page-select', fields={'page': 'tour:cache_tour', 'via': 'restore'}),
            dict(kind='group-start', id=3, name='cache-tour-init', fields={}),
            dict(kind='group-start', id=4, name='app-running', fields={}),
            dict(kind='group-start', id=5, name='window-close', fields={'window': (1 << 32) | 1}),
            dict(kind='group-end', id=5, outcome='success'),
            dict(kind='line', t=500, group=4, level='ERROR', target='gpui::window',
                 message='handling active status change for window WindowId(1v1): window not found',
                 known='gpui-active-status-after-close', fields={}),
            dict(kind='run-end', t=600),
        ]
        win_log = (
            '2026-12-19T10:00:00+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n'
            '2026-12-19T10:00:01+00:00 ERROR [crates/gpui/src/window.rs:2474] '
            'handling active status change for window WindowId(1v1): window not found\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            self._write_trace(tmp, win_entries, yard_log=win_log)
            trace_check(tmp, 'variable', os_name='windows')

        # Windows YARD#2 ERROR before window-close must still fail.
        before_close = [
            dict(kind='group-start', id=1, name='tour-open', fields={'tour': 'cache_tour', 'via': 'variable'}),
            dict(kind='group-start', id=2, name='page-select', fields={'page': 'tour:cache_tour', 'via': 'restore'}),
            dict(kind='group-start', id=3, name='cache-tour-init', fields={}),
            dict(kind='line', t=100, group=2, level='ERROR', target='gpui::window',
                 message='handling active status change for window WindowId(1v1): window not found',
                 known='gpui-active-status-after-close', fields={}),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            self._write_trace(tmp, before_close, yard_log=win_log)
            with self.assertRaises(AssertionError):
                trace_check(tmp, 'variable', os_name='windows')

        # Any other WARN or ERROR in trace or yard.log must still fail.
        for bad_line in (
            dict(kind='line', t=300, group=3, level='WARN', target='yard_shell::shell',
                 message='unexpected shell warning', fields={}),
            dict(kind='line', t=300, group=3, level='ERROR', target='yard_shell::system_events',
                 message='system events: power-source unavailable', fields={}),
            dict(kind='line', t=300, group=3, level='ERROR', target='yard_ui',
                 message='unexpected error', fields={}),
        ):
            with self.subTest(bad_line=bad_line), tempfile.TemporaryDirectory() as tmp:
                self._write_trace(tmp, linux_entries + [bad_line], yard_log=linux_log)
                with self.assertRaises(AssertionError):
                    trace_check(tmp, 'fresh', os_name='linux')

        with tempfile.TemporaryDirectory() as tmp:
            self._write_trace(
                tmp,
                linux_entries,
                yard_log=linux_log + '2026-12-19T10:00:01+00:00 WARN  [yard_ui] unexpected log warning\n',
            )
            with self.assertRaises(AssertionError):
                trace_check(tmp, 'fresh', os_name='linux')

    def test_variable_with_mounted_tour_list_view_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_trace(tmp, [
                dict(kind='group-start', id=1, name='tour-list-view', fields={}),
                dict(kind='group-start', id=2, name='tour-open', fields={'tour': 'cache_tour', 'via': 'variable'}),
                dict(kind='group-start', id=3, name='page-select', fields={'page': 'tour:cache_tour', 'via': 'restore'}),
                dict(kind='group-start', id=4, name='cache-tour-init', fields={}),
            ])
            with self.assertRaises(AssertionError):
                trace_check(tmp, 'variable', os_name='linux')

    def test_open_without_root_shown_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_trace(tmp, [
                dict(kind='group-start', id=1, name='tour-list-view', fields={}),
                dict(kind='group-start', id=2, name='tour-open', fields={'tour': 'cache_tour', 'via': 'list'}),
                dict(kind='group-start', id=3, name='page-open', fields={'page': 'tour:cache_tour'}),
                dict(kind='group-start', id=4, name='page-close', fields={'page': 'tour:cache_tour'}),
            ])
            with self.assertRaises(AssertionError):
                trace_check(tmp, 'open', os_name='linux')


if __name__ == '__main__':
    unittest.main()
