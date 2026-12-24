"""Unit tests for #83 list-row-controls native tree, coordinate plan, driver, report, and trace checks."""

from contextlib import redirect_stdout
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from checks import (
    FORBIDDEN_ID_PREFIX,
    FORBIDDEN_LABELS,
    LIST_NAME,
    REBUILD_BUTTON_NAME,
    REMOVE_BUTTON_NAME,
    ROW0_NAME,
    ROW1_NAME,
    check_tree,
    option2_target,
    remove_plan,
    trace_check,
)

REPO = Path(__file__).resolve().parents[2]
PIN = '9a30b9f40350b08a18f0a75106cf6f59ae637e15'


def make_roles(system):
    if system == 'linux':
        return dict(
            window='frame',
            list='list',
            item='list item',
            radiogroup='panel',
            radio='radio button',
            button='push button',
            switch='toggle button',
            label='label',
            status='status bar',
        )
    return dict(
        window='ControlType.Window',
        list='ControlType.List',
        item='ControlType.ListItem',
        radiogroup='ControlType.Group',
        radio='ControlType.RadioButton',
        button='ControlType.Button',
        switch='ControlType.Button',
        label='ControlType.Text',
        status='ControlType.StatusBar',
    )


def make_tree(
    system='linux',
    *,
    total=200,
    active_index=0,
    removed_row0=False,
    send_enabled=False,
    option2_selected=False,
    focused_target=None,
    status='200 rows \u00b7 Active 0 \u00b7 No control used',
    yard27=True,
    include_row3_duplicates=True,
):
    roles = make_roles(system)
    windows = system == 'windows'
    rows = []

    def add(name, role, parent=None, **kw):
        row = dict(
            id=len(rows),
            parent=parent,
            name=name,
            description='',
            role=role,
            aria_role='',
            focused=False,
            selected=False,
            checked=False,
            pressed=False,
            toggle_state=None,
            enabled=True,
            sensitive=True,
            n_actions=None if windows else 0,
            invocable=False if windows else None,
            position=None,
            size=None,
            text=name if role in (roles['label'], roles['status']) else '',
            bounds=None,
        )
        row.update(kw)
        rows.append(row)
        return row['id']

    def add_button(name, parent, *, enabled=True, focused=False, bounds=None):
        if windows:
            return add(
                name,
                roles['button'],
                parent,
                aria_role='button',
                enabled=enabled,
                sensitive=enabled,
                invocable=enabled,
                focused=focused,
                bounds=bounds,
            )
        return add(
            name,
            roles['button'],
            parent,
            enabled=True if (not enabled and yard27) else enabled,
            sensitive=True if (not enabled and yard27) else enabled,
            n_actions=1 if enabled else 0,
            focused=focused,
            bounds=bounds,
        )

    win = add('yard', roles['window'], bounds=[0, 0, 1024, 720])
    outside_btn = add_button(
        'Toggle Left Side Bar',
        win,
        enabled=True,
        focused=(focused_target == 'outside'),
        bounds=[8, 4, 24, 24],
    )
    _ = outside_btn
    add_button(REMOVE_BUTTON_NAME, win, enabled=True, bounds=[40, 120, 180, 28])
    add_button(REBUILD_BUTTON_NAME, win, enabled=True, bounds=[230, 120, 180, 28])

    lst = add(
        LIST_NAME,
        roles['list'],
        win,
        aria_role='list' if windows else '',
        focused=(focused_target == 'list'),
        bounds=[40, 160, 760, 336],
    )

    if removed_row0:
        row1 = add(
            ROW1_NAME,
            roles['item'],
            lst,
            aria_role='listitem' if windows else '',
            description='Item 1 of 199' if active_index == 0 else '',
            position=1,
            size=total,
            focused=(focused_target == 'row1'),
            bounds=[44, 164, 740, 52],
        )
        add(ROW1_NAME, roles['label'], row1, bounds=[52, 170, 60, 18])
        add('Message details', roles['label'], row1, bounds=[52, 192, 120, 18])
        row2 = add(
            'Row 2',
            roles['item'],
            lst,
            aria_role='listitem' if windows else '',
            description='',
            position=2,
            size=total,
            bounds=[44, 220, 740, 72],
        )
        add('Row 2', roles['label'], row2, bounds=[52, 226, 60, 18])
        add(status, roles['status'], win, bounds=[40, 510, 420, 22])
        return rows

    row0 = add(
        ROW0_NAME,
        roles['item'],
        lst,
        aria_role='listitem' if windows else '',
        description=f'Item 1 of {total}' if active_index == 0 else '',
        position=1,
        size=total,
        focused=(focused_target == 'row0'),
        bounds=[44, 164, 740, 256],
    )
    add(ROW0_NAME, roles['label'], row0, bounds=[52, 170, 60, 18])
    question = add(
        'Question',
        roles['radiogroup'],
        row0,
        aria_role='radiogroup' if windows else '',
        bounds=[52, 194, 200, 96],
    )
    add('Question', roles['label'], question, bounds=[52, 194, 80, 18])
    for idx, opt_name in enumerate(('Option 1', 'Option 2', 'Option 3')):
        sel = option2_selected and idx == 1
        opt_id = add(
            opt_name,
            roles['radio'],
            question,
            aria_role='radio' if windows else '',
            selected=sel,
            checked=sel if not windows else False,
            focused=(focused_target == f'option-{idx + 1}'),
            n_actions=None if windows else 1,
            position=idx + 1,
            size=3,
            bounds=[52, 216 + idx * 24, 120, 20],
        )
        add(opt_name, roles['label'], opt_id, bounds=[74, 216 + idx * 24, 80, 18])

    send_id = add_button(
        'Send',
        row0,
        enabled=send_enabled,
        focused=(focused_target == 'send'),
        bounds=[52, 296, 68, 28],
    )
    add('Send', roles['label'], send_id)

    approve_id = add_button(
        'Approve',
        row0,
        enabled=True,
        focused=(focused_target == 'approve'),
        bounds=[52, 332, 82, 28],
    )
    add('Approve', roles['label'], approve_id)

    hold_id = add_button(
        'Hold',
        row0,
        enabled=True,
        focused=(focused_target == 'hold'),
        bounds=[142, 332, 64, 28],
    )
    add('Hold', roles['label'], hold_id)

    reject_id = add_button(
        'Reject',
        row0,
        enabled=False,
        focused=(focused_target == 'reject'),
        bounds=[214, 332, 72, 28],
    )
    add('Reject', roles['label'], reject_id)

    add_button(
        'Open evidence',
        row0,
        enabled=True,
        focused=(focused_target == 'evidence'),
        bounds=[52, 368, 28, 28],
    )

    pin_id = add(
        'Pin',
        roles['switch'],
        row0,
        aria_role='switch' if windows else '',
        toggle_state='Off' if windows else None,
        pressed=False,
        focused=(focused_target == 'pin'),
        n_actions=None if windows else 1,
        invocable=False if windows else None,
        bounds=[88, 368, 72, 28],
    )
    add('Pin', roles['label'], pin_id)

    row1 = add(
        ROW1_NAME,
        roles['item'],
        lst,
        aria_role='listitem' if windows else '',
        description=f'Item 2 of {total}' if active_index == 1 else '',
        position=2,
        size=total,
        focused=(focused_target == 'row1'),
        bounds=[44, 424, 740, 52],
    )
    add(ROW1_NAME, roles['label'], row1, bounds=[52, 430, 60, 18])
    add('Message details', roles['label'], row1, bounds=[52, 452, 120, 18])

    if include_row3_duplicates:
        row3 = add(
            'Row 3',
            roles['item'],
            lst,
            aria_role='listitem' if windows else '',
            position=4,
            size=total,
            bounds=[44, 480, 740, 120],
        )
        q3 = add(
            'Question',
            roles['radiogroup'],
            row3,
            aria_role='radiogroup' if windows else '',
            bounds=[52, 500, 200, 80],
        )
        add(
            'Option 2',
            roles['radio'],
            q3,
            aria_role='radio' if windows else '',
            n_actions=None if windows else 1,
            position=2,
            size=3,
            bounds=[52, 540, 120, 20],
        )
        add_button('Approve', row3, enabled=True, bounds=[52, 570, 82, 28])

    add(status, roles['status'], win, bounds=[40, 510, 420, 22])
    return rows


def base_trace_rows(case_slug):
    rows = [
        dict(kind='group-start', t=10, id=1, name='app-startup', fields={}),
        dict(kind='group-start', t=20, id=2, parent=1, name='virtual-list-tour-init', fields={}),
        dict(
            kind='line', t=21, group=2, level='DEBUG', target='virtual_list_tour',
            message='placed the virtual list tour card', fields={},
        ),
        dict(kind='group-start', t=30, id=3, name='window-open', fields={}),
    ]
    gid = 100

    def add_focus(index, via):
        nonlocal gid
        gid += 1
        rows.extend([
            dict(
                kind='group-start', t=gid * 10, id=gid, name='virtual-list-control-focus',
                fields=dict(index=index, via=via),
            ),
            dict(
                kind='line', t=gid * 10 + 1, group=gid, level='DEBUG',
                target='yard_ui::virtual_list::controls', message='list control focused', fields={},
            ),
        ])

    def add_leave(index, reason):
        nonlocal gid
        gid += 1
        rows.extend([
            dict(
                kind='group-start', t=gid * 10, id=gid, name='virtual-list-control-leave',
                fields=dict(index=index, reason=reason),
            ),
            dict(
                kind='line', t=gid * 10 + 1, group=gid, level='DEBUG',
                target='yard_ui::virtual_list::controls', message='list control left', fields={},
            ),
        ])

    if case_slug == 'tab':
        for _ in range(5):
            add_focus(0, 'tab')
    elif case_slug == 'back':
        add_focus(0, 'tab')
        add_focus(0, 'tab')
        add_leave(0, 'escape')
        add_focus(0, 'tab')
        add_focus(0, 'tab')
        add_leave(0, 'arrow')
        add_focus(0, 'tab')
        add_leave(0, 'shift-tab')
    elif case_slug == 'act':
        add_focus(0, 'click')
        gid += 1
        rows.extend([
            dict(
                kind='group-start', t=gid * 10, id=gid, name='form-control-change',
                fields=dict(control='radio_group', id='virtual-list-tour-controls-row-0-question'),
            ),
            dict(
                kind='line', t=gid * 10 + 1, group=gid, level='DEBUG',
                target='yard_ui::radio_group', message='reporting form control change', fields={},
            ),
        ])
        add_focus(0, 'tab')
        gid += 1
        rows.append(dict(
            kind='group-start', t=gid * 10, id=gid, name='button-click',
            fields=dict(id='virtual-list-tour-controls-row-0-send'),
        ))
        add_focus(0, 'tab')
        gid += 1
        rows.append(dict(
            kind='group-start', t=gid * 10, id=gid, name='button-click',
            fields=dict(id='virtual-list-tour-controls-row-0-approve'),
        ))
    elif case_slug == 'remove':
        add_focus(0, 'tab')
        add_focus(0, 'tab')
        gid += 1
        rows.append(dict(
            kind='group-start', t=gid * 10, id=gid, name='button-click',
            fields=dict(id='virtual-list-tour-controls-remove-delayed'),
        ))
        gid += 1
        rows.append(dict(
            kind='group-start', t=gid * 10, id=gid, name='virtual-list-tour-delayed-change',
            fields=dict(remove=True),
        ))
        add_focus(0, 'click')
        gid += 1
        rows.append(dict(
            kind='group-start', t=gid * 10, id=gid, name='button-click',
            fields=dict(id='virtual-list-tour-controls-row-0-approve'),
        ))
        gid += 1
        rows.extend([
            dict(
                kind='group-start', t=gid * 10, id=gid, name='virtual-list-splice',
                fields=dict(removed=1, added=0, total=199),
            ),
            dict(
                kind='line', t=gid * 10 + 1, group=gid, level='DEBUG',
                target='yard_ui::virtual_list', message='list items spliced', fields={},
            ),
        ])
        add_leave(0, 'removed')
    return rows


class ListRowControlsTreeTests(unittest.TestCase):
    def test_all_valid_phases_pass_on_linux_and_windows(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                info = check_tree(make_tree(system), 'tree')
                if system == 'linux':
                    self.assertEqual(info['yard27_buttons'], ['Send', 'Reject'])
                else:
                    self.assertEqual(info['yard27_buttons'], [])

                check_tree(make_tree(system, focused_target='row0'), 'list-row0')
                check_tree(make_tree(system, focused_target='option-1'), 'tab-option-1')
                check_tree(make_tree(system, focused_target='approve'), 'tab-approve')
                check_tree(make_tree(system, focused_target='hold'), 'tab-hold')
                check_tree(make_tree(system, focused_target='evidence'), 'tab-evidence')
                check_tree(make_tree(system, focused_target='pin'), 'tab-pin')
                check_tree(make_tree(system, focused_target='outside'), 'tab-left-list')
                check_tree(
                    make_tree(
                        system,
                        active_index=1,
                        focused_target='row1',
                        status='200 rows \u00b7 Active 1 \u00b7 No control used',
                    ),
                    'back-row1',
                )
                check_tree(
                    make_tree(
                        system,
                        send_enabled=True,
                        option2_selected=True,
                        focused_target='option-2',
                        status='200 rows \u00b7 Active 0 \u00b7 Row 0: Choose option',
                    ),
                    'act-option-2',
                )
                check_tree(
                    make_tree(
                        system,
                        send_enabled=True,
                        option2_selected=True,
                        focused_target='send',
                        status='200 rows \u00b7 Active 0 \u00b7 Row 0: Choose option',
                    ),
                    'act-send-focused',
                )
                check_tree(
                    make_tree(
                        system,
                        send_enabled=True,
                        option2_selected=True,
                        focused_target='send',
                        status='200 rows \u00b7 Active 0 \u00b7 Row 0: Send',
                    ),
                    'act-after-send',
                )
                check_tree(
                    make_tree(
                        system,
                        send_enabled=True,
                        option2_selected=True,
                        focused_target='approve',
                        status='200 rows \u00b7 Active 0 \u00b7 Row 0: Send',
                    ),
                    'act-approve-focused',
                )
                check_tree(
                    make_tree(
                        system,
                        send_enabled=True,
                        option2_selected=True,
                        focused_target='approve',
                        status='200 rows \u00b7 Active 0 \u00b7 Row 0: Approve',
                    ),
                    'act-after-approve',
                )
                check_tree(
                    make_tree(
                        system,
                        total=199,
                        active_index=0,
                        removed_row0=True,
                        focused_target='row1',
                        status='199 rows \u00b7 Active 0 \u00b7 Row 0: Approve',
                    ),
                    'remove-after',
                )

    def test_linux_clean_disabled_state_reports_no_yard27(self):
        info = check_tree(make_tree('linux', yard27=False), 'tree')
        self.assertEqual(info['yard27_buttons'], [])

    def test_tree_mutations_fail(self):
        for system in ('linux', 'windows'):
            for mutation in (
                'wrong-list-name',
                'wrong-size-of-set',
                'wrong-row0-order',
                'control-outside-row0',
                'wrong-switch-role',
                'wrong-radiogroup-role',
                'send-enabled-initially',
                'reject-enabled-on-even-row0',
                'row1-has-control',
                'wrong-status',
                'focus-on-row0-during-tab',
                'focus-stays-in-list-after-pin',
                'row0-still-present-after-remove',
            ):
                with self.subTest(system=system, mutation=mutation):
                    phase = 'tree'
                    rows = make_tree(system)
                    if mutation == 'wrong-list-name':
                        next(r for r in rows if r['name'] == LIST_NAME)['name'] = 'Wrong list'
                    elif mutation == 'wrong-size-of-set':
                        next(r for r in rows if r['name'] == ROW0_NAME and r['position'] == 1)['size'] = 199
                    elif mutation == 'wrong-row0-order':
                        approve = next(r for r in rows if r['name'] == 'Approve' and r['role'] in ('push button', 'ControlType.Button'))
                        hold = next(r for r in rows if r['name'] == 'Hold' and r['role'] in ('push button', 'ControlType.Button'))
                        ia, ih = rows.index(approve), rows.index(hold)
                        rows[ia], rows[ih] = rows[ih], rows[ia]
                    elif mutation == 'control-outside-row0':
                        win_id = rows[0]['id']
                        next(r for r in rows if r['name'] == 'Hold' and r['role'] in ('push button', 'ControlType.Button'))['parent'] = win_id
                    elif mutation == 'wrong-switch-role':
                        pin = next(r for r in rows if r['name'] == 'Pin' and r['role'] in ('toggle button', 'ControlType.Button'))
                        if system == 'linux':
                            pin['role'] = 'push button'
                        else:
                            pin['aria_role'] = 'button'
                            pin['toggle_state'] = None
                    elif mutation == 'wrong-radiogroup-role':
                        q = next(r for r in rows if r['name'] == 'Question' and r['role'] in ('panel', 'ControlType.Group'))
                        if system == 'linux':
                            q['role'] = 'push button'
                        else:
                            q['aria_role'] = 'group'
                    elif mutation == 'send-enabled-initially':
                        rows = make_tree(system, send_enabled=True)
                    elif mutation == 'reject-enabled-on-even-row0':
                        rej = next(r for r in rows if r['name'] == 'Reject' and r['role'] in ('push button', 'ControlType.Button'))
                        if system == 'linux':
                            rej['n_actions'] = 1
                        else:
                            rej['enabled'] = True
                            rej['invocable'] = True
                    elif mutation == 'row1-has-control':
                        row1 = next(r for r in rows if r['name'] == ROW1_NAME and r['role'] in ('list item', 'ControlType.ListItem'))
                        rows.append(dict(
                            id=len(rows),
                            parent=row1['id'],
                            name='Unexpected',
                            role='push button' if system == 'linux' else 'ControlType.Button',
                            aria_role='button' if system == 'windows' else '',
                            enabled=True,
                            sensitive=True,
                            n_actions=1 if system == 'linux' else None,
                            invocable=True if system == 'windows' else None,
                            focused=False,
                        ))
                    elif mutation == 'wrong-status':
                        st = next(r for r in rows if ' rows ' in (r['name'] or ''))
                        st['name'] = '200 rows \u00b7 Active 1 \u00b7 No control used'
                    elif mutation == 'focus-on-row0-during-tab':
                        phase = 'tab-approve'
                        rows = make_tree(system, focused_target='row0')
                    elif mutation == 'focus-stays-in-list-after-pin':
                        phase = 'tab-left-list'
                        rows = make_tree(system, focused_target='pin')
                    elif mutation == 'row0-still-present-after-remove':
                        phase = 'remove-after'
                        rows = make_tree(system, focused_target='row0')

                    with self.assertRaises(AssertionError):
                        check_tree(rows, phase)

    def test_targets_pick_row0_controls_even_when_row3_is_built(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                rows = make_tree(system, include_row3_duplicates=True)
                opt2 = option2_target(rows)
                # Row 0 Option 2 is at y=240..260 (center 250), Row 3 Option 2 is at y=540..560.
                self.assertEqual((opt2['x'], opt2['y']), (52 + 60, 240 + 10))

                approve_rows = make_tree(system, focused_target='approve', include_row3_duplicates=True)
                plan = remove_plan(approve_rows)
                self.assertEqual((plan['remove_x'], plan['remove_y']), (40 + 90, 120 + 14))
                # Row 0 Approve is at y=332..360 (center 346), Row 3 Approve is at y=570..598.
                self.assertEqual((plan['approve_x'], plan['approve_y']), (52 + 41, 332 + 14))


class ListRowControlsTraceAndPrivacyTests(unittest.TestCase):
    def write_case(self, root, case_name, trace_rows, yard_log=None):
        case_dir = root / case_name
        logs = case_dir / 'home/logs'
        logs.mkdir(parents=True)
        (logs / 'lifecycle.jsonl').write_text(
            ''.join(json.dumps(r) + '\n' for r in trace_rows), encoding='utf-8'
        )
        default_log = (
            '2026-12-20T10:00:00+00:00 INFO  [yard_log::diagnostic_log] '
            'yard 0.1.0 (vn.risotech.yard) starting\n'
        )
        (logs / 'yard.log').write_text(
            default_log if yard_log is None else yard_log, encoding='utf-8'
        )
        return case_dir

    def test_valid_traces_pass_for_all_five_cases_and_both_os(self):
        for os_name in ('linux', 'windows'):
            for slug in ('tree', 'tab', 'back', 'act', 'remove'):
                with self.subTest(os_name=os_name, slug=slug):
                    with tempfile.TemporaryDirectory() as tmp:
                        root = Path(tmp)
                        case_dir = self.write_case(root, f'rowctl-{slug}', base_trace_rows(slug))
                        with patch.dict(os.environ, RESULTS=str(root)):
                            trace_check(case_dir, slug, os_name=os_name)

    def test_trace_rejects_activation_wrong_fields_missing_events_and_leaks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, RESULTS=str(root)):
                # Row activation in rowctl-act must fail.
                act_rows = base_trace_rows('act') + [
                    dict(kind='group-start', t=999, id=999, name='virtual-list-activate', fields=dict(index=0, via='key')),
                ]
                with self.assertRaisesRegex(AssertionError, 'Row activation must not occur'):
                    trace_check(self.write_case(root, 'rowctl-act-fail', act_rows), 'act', os_name='linux')

                # Missing reason=arrow in rowctl-back must fail.
                back_rows = [r for r in base_trace_rows('back') if r.get('fields', {}).get('reason') != 'arrow']
                with self.assertRaises(AssertionError):
                    trace_check(self.write_case(root, 'rowctl-back-fail', back_rows), 'back', os_name='linux')

                # Missing reason=removed in rowctl-remove must fail.
                rem_rows = [r for r in base_trace_rows('remove') if r.get('fields', {}).get('reason') != 'removed']
                with self.assertRaises(AssertionError):
                    trace_check(self.write_case(root, 'rowctl-rem-fail', rem_rows), 'remove', os_name='linux')

                # Extra field on virtual-list-control-focus must fail.
                extra_rows = copy.deepcopy(base_trace_rows('tab'))
                next(r for r in extra_rows if r.get('name') == 'virtual-list-control-focus')['fields']['id'] = 'x'
                with self.assertRaisesRegex(AssertionError, 'must carry only'):
                    trace_check(self.write_case(root, 'rowctl-extra-fail', extra_rows), 'tab', os_name='linux')

                # Control id leaked in virtual-list group must fail.
                id_leak = copy.deepcopy(base_trace_rows('tab'))
                id_leak.append(dict(
                    kind='line', t=888, group=2, level='DEBUG', target='yard_ui::virtual_list',
                    message=f'focused {FORBIDDEN_ID_PREFIX}-0-approve', fields={},
                ))
                with self.assertRaisesRegex(AssertionError, 'Control id leaked'):
                    trace_check(self.write_case(root, 'rowctl-id-leak', id_leak), 'tab', os_name='linux')

                # Control labels leaked in virtual-list group or yard.log must fail.
                for idx, label in enumerate(FORBIDDEN_LABELS):
                    with self.subTest(label=label):
                        lbl_rows = copy.deepcopy(base_trace_rows('tree'))
                        lbl_rows.append(dict(
                            kind='line', t=700, group=2, level='DEBUG', target='yard_ui::virtual_list',
                            message=f'saw {label} here', fields={},
                        ))
                        with self.assertRaisesRegex(AssertionError, 'label leaked'):
                            trace_check(self.write_case(root, f'rowctl-lbl-{idx}', lbl_rows), 'tree', os_name='linux')

                # Leak in yard.log must fail.
                bad_log = (
                    '2026-12-20T10:00:00+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 starting\n'
                    '2026-12-20T10:00:01+00:00 INFO  [yard_ui::virtual_list] Approve clicked\n'
                )
                with self.assertRaisesRegex(AssertionError, 'label leaked'):
                    trace_check(
                        self.write_case(root, 'rowctl-yardlog-leak', base_trace_rows('tree'), yard_log=bad_log),
                        'tree',
                        os_name='linux',
                    )

                # Unexpected WARN in yard.log must fail.
                warn_log = (
                    '2026-12-20T10:00:00+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 starting\n'
                    '2026-12-20T10:00:01+00:00 WARN  [yard_ui::virtual_list] duplicate control id in virtual list\n'
                )
                with self.assertRaises(AssertionError):
                    trace_check(
                        self.write_case(root, 'rowctl-warn-fail', base_trace_rows('tree'), yard_log=warn_log),
                        'tree',
                        os_name='linux',
                    )

    def test_report_attaches_json_and_yard27_without_masking_failures(self):
        spec = importlib.util.spec_from_file_location(
            'list_row_controls_report', REPO / 'features/list-row-controls/report.py'
        )
        report_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report_mod)
        feature = json.loads((REPO / 'features/list-row-controls/feature.json').read_text(encoding='utf-8'))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for slug in ('tree', 'tab', 'back', 'act', 'remove'):
                cdir = self.write_case(root, f'rowctl-{slug}', base_trace_rows(slug))
                (cdir / f'{slug}-atspi.json').write_text('[]', encoding='utf-8')
            (root / 'rowctl-tree' / 'known-yard-27.txt').write_text('YARD#27 observed\n', encoding='utf-8')

            fake_report = SimpleNamespace(
                ROOT=root,
                read_case=lambda name, os_name: dict(
                    case=name, status='PASS', detail='All checks passed.', evidence=[]
                ),
            )
            with patch.dict(os.environ, RESULTS=str(root)):
                summarized = report_mod.rows(fake_report, feature, 'linux')
            self.assertEqual(len(summarized), 5)
            self.assertTrue(all(r['status'] == 'PASS' for r in summarized), summarized)
            tree_row = summarized[0]
            self.assertIn('Behaviour passed. Known: YARD#27 disabled AT-SPI state.', tree_row['detail'])
            self.assertEqual(tree_row['known_issues'][0]['issue'], 'YARD#27')
            self.assertIn('rowctl-tree/known-yard-27.txt', tree_row['evidence'])

            # Real failure with known-yard-27.txt must stay FAIL and not say Behaviour passed.
            fail_report = SimpleNamespace(
                ROOT=root,
                read_case=lambda name, os_name: dict(
                    case=name, status='FAIL', detail='Unexpected ERROR', evidence=[]
                ),
            )
            with patch.dict(os.environ, RESULTS=str(root)):
                failed_rows = report_mod.rows(fail_report, feature, 'linux')
            self.assertEqual(failed_rows[0]['status'], 'FAIL')
            self.assertNotIn('Behaviour passed', failed_rows[0]['detail'])
            self.assertEqual(failed_rows[0]['known_issues'][0]['issue'], 'YARD#27')


class ListRowControlsLinuxDriverTests(unittest.TestCase):
    def load_driver(self):
        atspi = SimpleNamespace(init=lambda: None)
        repository = SimpleNamespace(Atspi=atspi, GLib=SimpleNamespace(Error=RuntimeError))
        gi_mod = SimpleNamespace(require_version=lambda *_: None, repository=repository)
        with patch.dict(sys.modules, {'gi': gi_mod, 'gi.repository': repository}):
            spec = importlib.util.spec_from_file_location(
                'list_row_controls_linux_atspi',
                REPO / 'features/list-row-controls/linux-atspi.py',
            )
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        return mod

    def test_click_point_and_remove_never_use_mousemove_sync(self):
        driver = self.load_driver()
        wx, wy = 80, 40
        calls = []

        with patch.object(driver, 'window_box', return_value=('77', wx, wy, 1024, 720)), \
             patch.object(driver, 'command', side_effect=lambda *args: calls.append(args)):
            driver.click_point(123, 112, 250)

        self.assertEqual(
            calls,
            [
                ('xdotool', 'windowactivate', '--sync', '77'),
                ('xdotool', 'mousemove', str(wx + 112), str(wy + 250), 'click', '1'),
            ],
        )

        calls.clear()
        approve_rows = make_tree('linux', focused_target='approve', include_row3_duplicates=True)
        plan = remove_plan(approve_rows)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'remove-approve-focused-atspi.json'
            p.write_text(json.dumps(approve_rows), encoding='utf-8')
            with redirect_stdout(io.StringIO()), \
                 patch.object(driver, 'window_box', return_value=('77', wx, wy, 1024, 720)), \
                 patch.object(driver, 'command', side_effect=lambda *args: calls.append(args)), \
                 patch.object(driver.time, 'sleep') as sleep_mock:
                driver.trigger_remove_and_refocus(123, str(p))
            sleep_mock.assert_called_once_with(0.12)

        self.assertEqual(
            calls,
            [
                ('xdotool', 'windowactivate', '--sync', '77'),
                ('xdotool', 'mousemove', str(wx + plan['remove_x']), str(wy + plan['remove_y']), 'click', '1'),
                ('xdotool', 'mousemove', str(wx + plan['approve_x']), str(wy + plan['approve_y']), 'click', '1'),
            ],
        )
        for cmd in calls:
            if cmd[:2] == ('xdotool', 'mousemove'):
                self.assertNotIn('--sync', cmd)

    def test_focus_list_row0_stops_on_row0_and_rejects_overshoot(self):
        driver = self.load_driver()
        seq = [
            make_tree('linux', focused_target='outside'),
            make_tree('linux', focused_target='row0'),
        ]
        idx = {'i': 0}

        def fake_snapshot(_pid):
            cur = seq[min(idx['i'], len(seq) - 1)]
            return cur

        def fake_cmd(*args):
            if args[:2] == ('xdotool', 'key'):
                idx['i'] += 1
            return ''

        with redirect_stdout(io.StringIO()), \
             patch.object(driver, 'activate', return_value='77'), \
             patch.object(driver, 'snapshot', side_effect=fake_snapshot), \
             patch.object(driver, 'command', side_effect=fake_cmd):
            driver.focus_list_row0(123)

        # Overshooting straight into Option 1 must raise.
        overshoot_seq = [
            make_tree('linux', focused_target='outside'),
            make_tree('linux', focused_target='option-1'),
        ]
        idx['i'] = 0
        with patch.object(driver, 'activate', return_value='77'), \
             patch.object(driver, 'snapshot', side_effect=lambda _pid: overshoot_seq[min(idx['i'], 1)]), \
             patch.object(driver, 'command', side_effect=fake_cmd), \
             self.assertRaisesRegex(AssertionError, 'overshot'):
            driver.focus_list_row0(123)

    def test_manifest_pin_and_scripts(self):
        manifest = json.loads((REPO / 'features/list-row-controls/feature.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['commit'], PIN)
        self.assertEqual(manifest['tour'], 'VIRTUAL_LIST_TOUR')
        self.assertEqual(manifest['issues'], {'linux': 0, 'windows': 0})
        expected = ['rowctl-tree', 'rowctl-tab', 'rowctl-back', 'rowctl-act', 'rowctl-remove']
        self.assertEqual(manifest['cases']['linux'], expected)
        self.assertEqual(manifest['cases']['windows'], expected)


if __name__ == '__main__':
    unittest.main()
