"""Unit tests for #85 text-completion native tree, PNG/OCR, driver, report, and trace checks."""

from contextlib import redirect_stdout
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from checks import (
    CLOSED_MESSAGE_LINES,
    CLOSED_SEARCH_TEXT,
    COMPLETION_TARGET,
    DIALOG_NAME,
    MESSAGE_NAME,
    OCR_TIMEOUT_EXIT,
    OPEN_DIALOG_NAME,
    PEOPLE,
    PEOPLE_FILTER_A,
    PERSON_NAME,
    SEARCH_NAME,
    THREADS,
    check_ocr,
    check_popup_visual,
    check_tree,
    crop_for_ocr,
    diff_images,
    read_png,
    trace_check,
    write_png,
)

REPO = Path(__file__).resolve().parents[2]
PIN = 'eab566facf27361e1a907eed780c0de100ae8592'


def make_roles(system):
    if system == 'linux':
        return dict(
            window='frame',
            heading='heading',
            edit='entry',
            button='push button',
            status='status bar',
            listbox='list box',
            option='list item',
            dialog='dialog',
        )
    return dict(
        window='ControlType.Window',
        heading='ControlType.Text',
        edit='ControlType.Edit',
        button='ControlType.Button',
        status='ControlType.StatusBar',
        listbox='ControlType.List',
        option='ControlType.ListItem',
        dialog='ControlType.Window',
    )


def make_tree(
    system='linux',
    *,
    win_bounds=(0, 0, 1024, 760),
    msg_value='',
    msg_doc=None,
    msg_bounds=(64, 150, 520, 24),
    msg_focused=False,
    msg_expanded=None,
    msg_ctrl_for=None,
    search_value='',
    search_doc=None,
    search_bounds=(64, 260, 520, 24),
    search_focused=False,
    open_dialog_bounds=(64, 340, 110, 28),
    open_dialog_focused=False,
    status='closed',
    list_owner=None,
    list_items=(),
    selected_index=0,
    option_focused_index=None,
    option_positions=None,
    option_size=None,
    dialog_open=False,
    dialog_bounds=(240, 220, 420, 180),
    dialog_aria_role='dialog',
    person_value='',
    person_doc=None,
    person_bounds=(264, 310, 372, 24),
    person_focused=False,
    person_expanded=None,
    person_ctrl_for=None,
    has_text_iface=True,
    has_value_pattern=True,
    has_text_pattern=True,
):
    roles = make_roles(system)
    windows = system == 'windows'
    wx, wy, ww, wh = win_bounds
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
            expanded=None,
            position=None,
            size=None,
            controller_for=None,
            text=name if role in (roles['heading'], roles['status']) else '',
            value='',
            bounds=None,
        )
        if windows:
            row.update(
                offscreen=False,
                has_value_pattern=False,
                has_text_pattern=False,
                document_text=None,
            )
        else:
            row.update(
                has_text_iface=(role in (roles['heading'], roles['status'])),
                multiline=None,
                single_line=None,
            )
        row.update(kw)
        rows.append(row)
        return row['id']

    win = add(
        'yard',
        roles['window'],
        bounds=[wx, wy, ww, wh],
        client_bounds=[wx, wy, ww, wh],
    )

    def add_field(name, parent, bounds, val, doc, focused, multiline, expanded, ctrl_for):
        extra = dict(
            focused=focused,
            value=val,
            text=val,
            bounds=list(bounds),
            expanded=expanded,
            controller_for=ctrl_for,
        )
        if windows:
            extra.update(
                has_value_pattern=has_value_pattern,
                has_text_pattern=has_text_pattern,
                document_text=val if doc is None else doc,
            )
        else:
            extra.update(
                has_text_iface=has_text_iface,
                multiline=multiline,
                single_line=not multiline,
            )
        return add(name, roles['edit'], parent, **extra)

    def attach_list(owner_id):
        lb = add('', roles['listbox'], owner_id, size=len(list_items))
        total = len(list_items) if option_size is None else option_size
        focus_idx = selected_index if option_focused_index is None else option_focused_index
        for idx, (label, detail) in enumerate(list_items):
            pos = (idx + 1) if option_positions is None else option_positions[idx]
            add(
                label,
                roles['option'],
                lb,
                description=detail,
                selected=(idx == selected_index),
                focused=(idx == focus_idx),
                position=pos,
                size=total,
            )

    # Include SectionHeader headings sharing the field names to prove we never collide.
    add(MESSAGE_NAME, roles['heading'], win, bounds=[msg_bounds[0], msg_bounds[1] - 28, msg_bounds[2], 22])
    auto_msg_exp = (list_owner == 'message') if msg_expanded is None else msg_expanded
    auto_msg_ctrl = ([roles['listbox']] if list_owner == 'message' else []) if msg_ctrl_for is None else msg_ctrl_for
    msg_id = add_field(
        MESSAGE_NAME,
        win,
        msg_bounds,
        msg_value,
        msg_doc,
        msg_focused and list_owner != 'message',
        True,
        auto_msg_exp if windows else False,
        auto_msg_ctrl,
    )
    if list_owner == 'message' and list_items:
        attach_list(msg_id)

    add(status, roles['status'], win, bounds=[msg_bounds[0], msg_bounds[1] + msg_bounds[3] + 10, 240, 20])

    add(SEARCH_NAME, roles['heading'], win, bounds=[search_bounds[0], search_bounds[1] - 28, search_bounds[2], 22])
    search_id = add_field(
        SEARCH_NAME,
        win,
        search_bounds,
        search_value,
        search_doc,
        search_focused and list_owner != 'search',
        False,
        (list_owner == 'search') if windows else False,
        [roles['listbox']] if list_owner == 'search' else [],
    )
    if list_owner == 'search' and list_items:
        attach_list(search_id)

    add(
        OPEN_DIALOG_NAME,
        roles['heading'],
        win,
        bounds=[open_dialog_bounds[0], open_dialog_bounds[1] - 28, 160, 22],
    )
    add(
        OPEN_DIALOG_NAME,
        roles['button'],
        win,
        bounds=list(open_dialog_bounds),
        focused=open_dialog_focused,
    )

    if dialog_open:
        dlg_id = add(
            DIALOG_NAME,
            roles['dialog'],
            win,
            bounds=list(dialog_bounds),
            aria_role=dialog_aria_role if windows else '',
        )
        auto_person_exp = (list_owner == 'person') if person_expanded is None else person_expanded
        auto_person_ctrl = (
            ([roles['listbox']] if list_owner == 'person' else [])
            if person_ctrl_for is None
            else person_ctrl_for
        )
        person_id = add_field(
            PERSON_NAME,
            dlg_id,
            person_bounds,
            person_value,
            person_doc,
            person_focused and list_owner != 'person',
            False,
            auto_person_exp if windows else False,
            auto_person_ctrl,
        )
        if list_owner == 'person' and list_items:
            attach_list(person_id)

    return rows


def write_trace_and_log(case_dir, records, *, log_extra='', stdout_text='', stderr_text=''):
    logs = Path(case_dir) / 'home/logs'
    logs.mkdir(parents=True, exist_ok=True)
    (logs / 'lifecycle.jsonl').write_text(
        ''.join(json.dumps(r) + '\n' for r in records),
        encoding='utf-8',
    )
    base_log = '2026-12-21T03:00:00+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n'
    (logs / 'yard.log').write_text(base_log + log_extra, encoding='utf-8')
    if stdout_text:
        (Path(case_dir) / 'stdout.log').write_text(stdout_text, encoding='utf-8')
    if stderr_text:
        (Path(case_dir) / 'stderr.log').write_text(stderr_text, encoding='utf-8')


def grp(gid, name, *, t=1000, parent=None, **fields):
    return dict(kind='group-start', t=t, id=gid, parent=parent, name=name, fields=fields)


def end_grp(gid, *, t=2000, outcome='success'):
    return dict(kind='group-end', t=t, id=gid, outcome=outcome)


def line(gid, level, msg, *, t=1500, target=COMPLETION_TARGET, **fields):
    return dict(kind='line', t=t, group=gid, level=level, target=target, message=msg, fields=fields)


class CompleteTreeTests(unittest.TestCase):
    def test_initial_and_a11y_interface_checks(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                info = check_tree(make_tree(system), 'initial')
                self.assertEqual(info['status_text'], 'closed')
                check_tree(make_tree(system, msg_focused=True), 'message-focused')

                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, msg_value='stale'), 'initial')
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, status='7 items'), 'initial')

                if system == 'linux':
                    with self.assertRaisesRegex(AssertionError, 'AT-SPI Text interface'):
                        check_tree(make_tree(system, has_text_iface=False), 'initial')
                else:
                    with self.assertRaisesRegex(AssertionError, 'ValuePattern'):
                        check_tree(make_tree(system, has_value_pattern=False), 'initial')
                    with self.assertRaisesRegex(AssertionError, 'TextPattern'):
                        check_tree(make_tree(system, has_text_pattern=False), 'initial')
                    with self.assertRaisesRegex(AssertionError, 'document_text mismatch'):
                        check_tree(make_tree(system, msg_value='a', msg_doc='b'), 'initial')

    def test_complete_open_phases_and_mutations(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                open_at = make_tree(
                    system,
                    msg_value='Hi @',
                    status='7 items',
                    list_owner='message',
                    list_items=PEOPLE,
                    selected_index=0,
                )
                info = check_tree(open_at, 'open-at')
                self.assertEqual(info['popup_side'], 'below')

                open_a = make_tree(
                    system,
                    msg_value='Hi @a',
                    status='5 items',
                    list_owner='message',
                    list_items=PEOPLE_FILTER_A,
                    selected_index=0,
                )
                check_tree(open_a, 'open-at-a')

                # Wrong option ordering (Ada and Alan not first) fails.
                wrong_order = make_tree(
                    system,
                    msg_value='Hi @a',
                    status='5 items',
                    list_owner='message',
                    list_items=tuple(reversed(PEOPLE_FILTER_A)),
                    selected_index=0,
                )
                with self.assertRaisesRegex(AssertionError, 'Expected completion options'):
                    check_tree(wrong_order, 'open-at-a')

                # Wrong active-descendant focus fails.
                wrong_focus = make_tree(
                    system,
                    msg_value='Hi @',
                    status='7 items',
                    list_owner='message',
                    list_items=PEOPLE,
                    selected_index=0,
                    option_focused_index=2,
                )
                with self.assertRaisesRegex(AssertionError, 'active-descendant focused'):
                    check_tree(wrong_focus, 'open-at')

                # Wrong 1-based position or size metadata fails.
                bad_pos = make_tree(
                    system,
                    msg_value='Hi @',
                    status='7 items',
                    list_owner='message',
                    list_items=PEOPLE,
                    selected_index=0,
                    option_positions=list(range(0, 7)),
                )
                with self.assertRaisesRegex(AssertionError, '1-based position'):
                    check_tree(bad_pos, 'open-at')

                if system == 'windows':
                    not_expanded = make_tree(
                        system,
                        msg_value='Hi @',
                        status='7 items',
                        list_owner='message',
                        list_items=PEOPLE,
                        selected_index=0,
                        msg_expanded=False,
                    )
                    with self.assertRaisesRegex(AssertionError, 'ExpandCollapseState Expanded'):
                        check_tree(not_expanded, 'open-at')

    def test_complete_keys_phases_and_mutations(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                check_tree(
                    make_tree(
                        system,
                        msg_value='Hi @a',
                        status='5 items',
                        list_owner='message',
                        list_items=PEOPLE_FILTER_A,
                        selected_index=0,
                    ),
                    'keys-open',
                )
                check_tree(
                    make_tree(
                        system,
                        msg_value='Hi @a',
                        status='5 items',
                        list_owner='message',
                        list_items=PEOPLE_FILTER_A,
                        selected_index=1,
                    ),
                    'keys-down',
                )
                # Leaving selection on index 0 fails keys-down.
                with self.assertRaisesRegex(AssertionError, 'selected=False'):
                    check_tree(
                        make_tree(
                            system,
                            msg_value='Hi @a',
                            status='5 items',
                            list_owner='message',
                            list_items=PEOPLE_FILTER_A,
                            selected_index=0,
                        ),
                        'keys-down',
                    )
                check_tree(
                    make_tree(
                        system,
                        msg_value='Hi @alan ',
                        msg_focused=True,
                        status='Accepted: @alan; closed',
                    ),
                    'keys-accepted',
                )
                # Missing trailing space fails.
                with self.assertRaisesRegex(AssertionError, 'trailing space'):
                    check_tree(
                        make_tree(
                            system,
                            msg_value='Hi @alan',
                            msg_focused=True,
                            status='Accepted: @alan; closed',
                        ),
                        'keys-accepted',
                    )
                check_tree(
                    make_tree(
                        system,
                        msg_value='Hi @a',
                        msg_focused=True,
                        status='Accepted: @alan; closed',
                    ),
                    'keys-undone',
                )
                check_tree(
                    make_tree(
                        system,
                        msg_value='Hi @a @a',
                        status='Accepted: @alan; 5 items',
                        list_owner='message',
                        list_items=PEOPLE_FILTER_A,
                        selected_index=0,
                    ),
                    'keys-reopened',
                )
                check_tree(
                    make_tree(
                        system,
                        msg_value='Hi @a @a',
                        msg_focused=True,
                        status='Accepted: @alan; closed',
                    ),
                    'keys-escaped',
                )
                check_tree(
                    make_tree(
                        system,
                        msg_value='Hi @a @ad',
                        msg_focused=True,
                        status='Accepted: @alan; closed',
                    ),
                    'keys-after-escape-d',
                )
                # Reopening after Escape + 'd' fails.
                reopened_bug = make_tree(
                    system,
                    msg_value='Hi @a @ad',
                    status='Accepted: @alan; 1 item',
                    list_owner='message',
                    list_items=(('Ada', 'Mathematician'),),
                    selected_index=0,
                )
                with self.assertRaises(AssertionError):
                    check_tree(reopened_bug, 'keys-after-escape-d')

    def test_complete_pending_phases_and_mutations(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                check_tree(
                    make_tree(system, msg_value='#', msg_focused=True, status='closed'),
                    'pending-immediate',
                )
                # List opening immediately at 0ms must fail pending-immediate.
                early = make_tree(
                    system,
                    msg_value='#',
                    status='4 items',
                    list_owner='message',
                    list_items=THREADS,
                    selected_index=0,
                )
                with self.assertRaises(AssertionError):
                    check_tree(early, 'pending-immediate')

                check_tree(early, 'pending-ready')
                check_tree(
                    make_tree(
                        system,
                        msg_value='#release-notes ',
                        msg_focused=True,
                        status='Accepted: #release-notes; closed',
                    ),
                    'pending-accepted',
                )
                # Tab stealing focus to Search fails pending-accepted.
                stole_focus = make_tree(
                    system,
                    msg_value='#release-notes ',
                    msg_focused=False,
                    search_focused=True,
                    status='Accepted: #release-notes; closed',
                )
                with self.assertRaises(AssertionError):
                    check_tree(stole_focus, 'pending-accepted')

    def test_complete_closed_keys_phases(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                init = make_tree(system, msg_bounds=(64, 150, 520, 24))
                after_nl = make_tree(
                    system,
                    msg_value='\n'.join(CLOSED_MESSAGE_LINES),
                    msg_bounds=(64, 150, 520, 48),
                    msg_focused=True,
                )
                check_tree(after_nl, 'closed-message-newline', refs={'initial': init})

                # No height growth after newline fails.
                no_grow = make_tree(
                    system,
                    msg_value='\n'.join(CLOSED_MESSAGE_LINES),
                    msg_bounds=(64, 150, 520, 24),
                    msg_focused=True,
                )
                with self.assertRaisesRegex(AssertionError, 'grow auto-height Message'):
                    check_tree(no_grow, 'closed-message-newline', refs={'initial': init})

                check_tree(
                    make_tree(system, search_value=CLOSED_SEARCH_TEXT, search_focused=True),
                    'closed-search-focused',
                )
                check_tree(
                    make_tree(
                        system,
                        search_value=CLOSED_SEARCH_TEXT,
                        search_focused=False,
                        open_dialog_focused=True,
                    ),
                    'closed-search-tabbed',
                )
                # Tab staying stuck in Search fails.
                stuck = make_tree(system, search_value=CLOSED_SEARCH_TEXT, search_focused=True)
                with self.assertRaisesRegex(AssertionError, 'move focus out of Search'):
                    check_tree(stuck, 'closed-search-tabbed')

    def test_complete_dialog_phases_and_mutations(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                check_tree(
                    make_tree(system, dialog_open=True, person_focused=True),
                    'dialog-open',
                )
                check_tree(
                    make_tree(
                        system,
                        dialog_open=True,
                        person_value='@',
                        status='7 items',
                        list_owner='person',
                        list_items=PEOPLE,
                        selected_index=0,
                    ),
                    'dialog-list-open',
                )
                check_tree(
                    make_tree(
                        system,
                        dialog_open=True,
                        person_value='@',
                        person_focused=True,
                        status='closed',
                    ),
                    'dialog-list-closed',
                )
                # First Escape closing the whole dialog fails dialog-list-closed.
                with self.assertRaisesRegex(AssertionError, 'Expected one'):
                    check_tree(make_tree(system, dialog_open=False), 'dialog-list-closed')

                check_tree(make_tree(system, dialog_open=False), 'dialog-closed')
                # Dialog lingering after second Escape fails dialog-closed.
                with self.assertRaisesRegex(AssertionError, 'Second Escape must close'):
                    check_tree(
                        make_tree(system, dialog_open=True, person_value='@', person_focused=True),
                        'dialog-closed',
                    )


class CompleteImageAndOcrTests(unittest.TestCase):
    def test_popup_visual_and_modal_scrim_ocr_crop(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            w, h = 420, 380
            scrim = bytes((80, 84, 92))
            popup_bg = bytes((248, 248, 250))
            text_fg = bytes((25, 25, 30))

            before = tmp / 'dialog-open.png'
            after = tmp / 'dialog-list-open.png'
            write_png(before, w, h, [scrim * w for _ in range(h)])

            rows_after = [bytearray(scrim * w) for _ in range(h)]
            # Draw a 200x160 bright popup at (80, 120) on top of the dark modal scrim.
            for y in range(120, 280):
                for x in range(80, 280):
                    o = x * 3
                    rows_after[y][o:o + 3] = text_fg if (y % 20 == 10 and 96 <= x <= 200) else popup_bg
            write_png(after, w, h, rows_after)

            vis = check_popup_visual(
                before,
                after,
                [76, 94, 240, 24],
                [68, 118, 320, 250],
                side='below',
                min_changed=1000,
                min_h=110,
            )
            self.assertEqual(vis['bbox'], [80, 120, 200, 160])

            # Interior median must detect bright popup_bg (not invert to dark!).
            crop = tmp / 'crop.png'
            crop_for_ocr(after, crop, vis['bbox'], padding=8, scale=2)
            _, _, ch, c_rows = read_png(crop)
            self.assertEqual(tuple(c_rows[0][:ch]), (248, 248, 250))

            # Identical images must fail diff check.
            with self.assertRaisesRegex(AssertionError, 'changed pixels'):
                diff_images(before, before, min_changed=1)

            # Tiny status-only change must fail popup bbox size check.
            tiny = tmp / 'tiny.png'
            rows_tiny = [bytearray(scrim * w) for _ in range(h)]
            for y in range(120, 138):
                for x in range(80, 140):
                    rows_tiny[y][x * 3:x * 3 + 3] = popup_bg
            write_png(tiny, w, h, rows_tiny)
            with self.assertRaisesRegex(AssertionError, 'Expected popup visual bbox'):
                check_popup_visual(
                    before,
                    tiny,
                    [76, 94, 240, 24],
                    [68, 118, 320, 250],
                    side='below',
                    min_changed=100,
                    min_h=110,
                )

    def test_check_ocr_present_absent_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / 'crop.png'
            write_png(img, 4, 4, [b'\xff' * 12] * 4)
            with patch('checks.subprocess.check_output', return_value='Ada\nAlan\nGrace\nBarbara\n'):
                out = check_ocr(
                    'tesseract',
                    img,
                    present=[r'Ada', r'Alan', r'Grace', r'Barbara'],
                    absent=[r'Linus', r'\bKen\b'],
                )
                self.assertIn('Alan', out)
            with patch('checks.subprocess.check_output', return_value='Ada\nLinus\n'), \
                 self.assertRaisesRegex(AssertionError, 'OCR mismatch'):
                check_ocr('tesseract', img, present=[r'Ada'], absent=[r'Linus'])
            timeout = subprocess.TimeoutExpired(['tesseract'], 30)
            with patch('checks.subprocess.check_output', side_effect=timeout):
                with self.assertRaises(SystemExit) as err:
                    check_ocr('tesseract', img, present=['Ada'])
                self.assertEqual(err.exception.code, OCR_TIMEOUT_EXIT)


class CompleteTracePrivacyAndReportTests(unittest.TestCase):
    def run_trace(self, slug, records, **kw):
        os_name = kw.pop('os_name', 'linux')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_dir = root / f'complete-{slug}'
            write_trace_and_log(case_dir, records, **kw)
            with patch.dict(os.environ, {'RESULTS': str(root)}):
                trace_check(case_dir, slug, os_name=os_name)

    def test_complete_open_trace_and_schema_mutations(self):
        valid = [
            grp(1, 'text-area-tour-init', t=100),
            end_grp(1, t=200),
            grp(402, 'app-running', t=300),
            grp(2, 'text-completion', t=1000, parent=402, trigger='@'),
            line(2, 'DEBUG', 'text-completion-items', t=1010, count=7),
            line(2, 'TRACE', 'text-completion query', t=1011, count=7),
            line(2, 'DEBUG', 'text-completion-items', t=2010, count=5),
            line(2, 'TRACE', 'text-completion query', t=2011, count=5),
            line(2, 'DEBUG', 'text-completion-close', t=3000, reason='blur'),
            end_grp(2, t=3010),
        ]
        # Child of app-running (live app behavior) and top-level parent=None both pass.
        self.run_trace('open', valid)
        top_level = copy.deepcopy(valid)
        top_level[3]['parent'] = None
        self.run_trace('open', top_level)

        # Non-completion intermediate parent under app-running also passes.
        wrapped = copy.deepcopy(valid)
        wrapped.insert(3, grp(500, 'text-area-edit', t=990, parent=402, kind='type'))
        wrapped[4]['parent'] = 500
        wrapped.append(end_grp(500, t=3020))
        self.run_trace('open', wrapped)

        # Directly nested text-completion inside another text-completion must fail.
        direct_nested = copy.deepcopy(valid) + [
            grp(3, 'text-completion', t=1500, parent=2, trigger='@'),
            line(3, 'DEBUG', 'text-completion-items', t=1510, count=1),
            line(3, 'DEBUG', 'text-completion-close', t=1520, reason='blur'),
            end_grp(3, t=1530),
        ]
        with self.assertRaisesRegex(AssertionError, 'must not nest inside another text-completion'):
            self.run_trace('open', direct_nested)

        # Indirectly nested text-completion (through an intermediate group) must fail.
        indirect_nested = copy.deepcopy(valid) + [
            grp(501, 'text-area-edit', t=1490, parent=2, kind='type'),
            grp(3, 'text-completion', t=1500, parent=501, trigger='@'),
            line(3, 'DEBUG', 'text-completion-items', t=1510, count=1),
            line(3, 'DEBUG', 'text-completion-close', t=1520, reason='blur'),
            end_grp(3, t=1530),
            end_grp(501, t=1540),
        ]
        with self.assertRaisesRegex(AssertionError, 'must not nest inside another text-completion'):
            self.run_trace('open', indirect_nested)

        # Forbidden query field on completion line must fail.
        leaked_key = copy.deepcopy(valid)
        leaked_key[4]['fields']['query'] = 'a'
        with self.assertRaisesRegex(AssertionError, 'Forbidden privacy fields'):
            self.run_trace('open', leaked_key)

        # Wrong count sequence must fail.
        bad_counts = copy.deepcopy(valid)
        bad_counts[6]['fields']['count'] = 6
        with self.assertRaisesRegex(AssertionError, r'\[7, 5\]'):
            self.run_trace('open', bad_counts)

    def test_windows_yard2_known_close_issue_allowed_and_unclosed_rejected(self):
        err_msg = 'handling active status change for window WindowId(1v1): window not found'
        yard2_log = (
            '2026-12-21T03:00:05+00:00 ERROR [crates/gpui/src/window.rs:2474] '
            + err_msg + '\n'
        )
        base = [
            grp(1, 'text-area-tour-init', t=100),
            end_grp(1, t=200),
            grp(402, 'app-running', t=300),
            grp(2, 'text-completion', t=1000, parent=402, trigger='@'),
            line(2, 'DEBUG', 'text-completion-items', t=1010, count=7),
            line(2, 'TRACE', 'text-completion query', t=1011, count=7),
            line(2, 'DEBUG', 'text-completion-close', t=2000, reason='escape'),
            end_grp(2, t=2010),
        ]
        after_close = base + [
            grp(3, 'window-close', t=4_500_000, parent=402, window=4294967297),
            end_grp(3, t=4_505_000),
            line(402, 'ERROR', err_msg, t=4_510_000, target='gpui::window'),
            grp(4, 'app-shutdown', t=4_520_000),
            end_grp(4, t=4_530_000),
            dict(kind='run-end', t=4_535_000),
        ]
        # Known YARD#2 at close on Windows passes through shared diagnostic_check.
        self.run_trace('dialog', after_close, os_name='windows', log_extra=yard2_log)

        # Without window-close/app-shutdown in lifecycle or stderr, the same error must fail.
        with self.assertRaisesRegex(AssertionError, 'unexpected yard.log'):
            self.run_trace('dialog', base, os_name='windows', log_extra=yard2_log)

    def test_complete_keys_trace_requires_accept_undo_escape_and_no_reopen(self):
        valid = [
            grp(1, 'text-area-tour-init', t=100),
            end_grp(1, t=200),
            grp(2, 'text-completion', t=1000, trigger='@'),
            line(2, 'DEBUG', 'text-completion-items', t=1010, count=7),
            line(2, 'TRACE', 'text-completion query', t=1011, count=7),
            line(2, 'DEBUG', 'text-completion-items', t=1500, count=5),
            line(2, 'TRACE', 'text-completion query', t=1501, count=5),
            line(2, 'DEBUG', 'text-completion-accept', t=2000, index=1),
            line(2, 'DEBUG', 'text-completion-close', t=2001, reason='accept'),
            end_grp(2, t=2002),
            grp(3, 'text-area-edit', t=3000, kind='undo'),
            end_grp(3, t=3010),
            grp(4, 'text-completion', t=4000, trigger='@'),
            line(4, 'DEBUG', 'text-completion-items', t=4010, count=7),
            line(4, 'DEBUG', 'text-completion-items', t=4500, count=5),
            line(4, 'DEBUG', 'text-completion-close', t=5000, reason='escape'),
            end_grp(4, t=5001),
        ]
        self.run_trace('keys', valid)

        # Third group opening after typing 'd' fails.
        reopened = copy.deepcopy(valid) + [
            grp(5, 'text-completion', t=6000, trigger='@'),
            line(5, 'DEBUG', 'text-completion-items', t=6010, count=1),
            line(5, 'DEBUG', 'text-completion-close', t=6020, reason='blur'),
            end_grp(5, t=6021),
        ]
        with self.assertRaisesRegex(AssertionError, 'Expected 2 text-completion groups'):
            self.run_trace('keys', reopened)

        # Missing undo between groups fails.
        no_undo = [r for r in valid if r.get('name') != 'text-area-edit']
        with self.assertRaisesRegex(AssertionError, 'kind=undo'):
            self.run_trace('keys', no_undo)

    def test_complete_pending_trace_enforces_delay_and_tab_accept(self):
        valid = [
            grp(1, 'text-area-tour-init', t=100),
            end_grp(1, t=200),
            line(0, 'TRACE', 'text-completion query', t=1_000_000, count=0),
            grp(2, 'text-completion', t=1_310_000, trigger='#'),
            line(2, 'DEBUG', 'text-completion-items', t=1_310_010, count=4),
            line(2, 'TRACE', 'text-completion query', t=1_310_015, count=4),
            line(2, 'DEBUG', 'text-completion-accept', t=1_500_000, index=0),
            line(2, 'DEBUG', 'text-completion-close', t=1_500_010, reason='accept'),
            end_grp(2, t=1_500_020),
        ]
        self.run_trace('pending', valid)

        # Resolving immediately (< 250ms) fails delay check.
        too_fast = copy.deepcopy(valid)
        too_fast[3]['t'] = 1_020_000
        with self.assertRaisesRegex(AssertionError, '250000us delay'):
            self.run_trace('pending', too_fast)

    def test_complete_closed_keys_and_dialog_traces(self):
        closed_valid = [
            grp(1, 'text-area-tour-init', t=100),
            end_grp(1, t=200),
            grp(2, 'text-area-edit', t=1000, kind='newline'),
            end_grp(2, t=1010),
        ]
        self.run_trace('closed-keys', closed_valid)
        with self.assertRaisesRegex(AssertionError, 'must not open any text-completion'):
            self.run_trace(
                'closed-keys',
                closed_valid + [grp(3, 'text-completion', t=2000, trigger='@'), end_grp(3, t=2010)],
            )

        dialog_valid = [
            grp(1, 'text-area-tour-init', t=100),
            end_grp(1, t=200),
            grp(2, 'text-completion', t=1000, trigger='@'),
            line(2, 'DEBUG', 'text-completion-items', t=1010, count=7),
            line(2, 'TRACE', 'text-completion query', t=1011, count=7),
            line(2, 'DEBUG', 'text-completion-close', t=2000, reason='escape'),
            end_grp(2, t=2010),
        ]
        self.run_trace('dialog', dialog_valid)

    def test_privacy_catches_leaks_without_false_positives_on_framework_words(self):
        base = [
            grp(1, 'text-area-tour-init', t=100),
            end_grp(1, t=200),
            grp(2, 'text-completion', t=1000, trigger='@'),
            line(2, 'DEBUG', 'text-completion-items', t=1010, count=7),
            line(2, 'TRACE', 'text-completion query', t=1011, count=7),
            line(2, 'DEBUG', 'text-completion-close', t=2000, reason='escape'),
            end_grp(2, t=2010),
        ]
        # Benign framework log containing "adapter", "token", "balance" must NOT false-positive.
        benign = '2026-12-21T03:00:01+00:00 INFO [wgpu] adapter token balance ready\n'
        self.run_trace('dialog', base, log_extra=benign)

        # Leaked person label, handle, detail, or typed phrase in any stream MUST fail.
        for destination, leak in (
            ('yard.log', '2026-12-21T03:00:01+00:00 INFO [test] selected Alan\n'),
            ('lifecycle', 'Grace'),
            ('stdout', 'Mathematician\n'),
            ('stderr', '@alan\n'),
        ):
            with self.subTest(destination=destination, leak=leak):
                recs = copy.deepcopy(base)
                kw = {}
                if destination == 'yard.log':
                    kw['log_extra'] = leak
                elif destination == 'lifecycle':
                    recs.append(dict(kind='line', t=2500, group=1, level='DEBUG', target='x', message=leak, fields={}))
                elif destination == 'stdout':
                    kw['stdout_text'] = leak
                else:
                    kw['stderr_text'] = leak
                with self.assertRaisesRegex(AssertionError, 'Privacy check failed'):
                    self.run_trace('dialog', recs, **kw)

        # Unexpected WARN or ERROR fails.
        for level in ('WARN', 'ERROR'):
            with self.subTest(level=level), self.assertRaises(AssertionError):
                self.run_trace(
                    'dialog',
                    base,
                    log_extra=f'2026-12-21T03:00:01+00:00 {level} [{COMPLETION_TARGET}] unexpected {level}\n',
                )

    def test_report_summarizes_evidence_and_fails_on_bad_trace(self):
        spec = importlib.util.spec_from_file_location(
            'text_completion_report', REPO / 'features/text-completion/report.py'
        )
        report_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report_mod)
        feature = json.loads((REPO / 'features/text-completion/feature.json').read_text(encoding='utf-8'))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_dir = root / 'complete-open'
            write_trace_and_log(case_dir, [grp(1, 'text-area-tour-init')])
            (case_dir / 'open-at-atspi.json').write_text('[]', encoding='utf-8')
            fake_report = SimpleNamespace(
                ROOT=root,
                read_case=lambda name, os_name: dict(
                    case=name,
                    status='PASS' if name == 'complete-open' else 'FAIL',
                    detail='ok' if name == 'complete-open' else 'failed',
                    evidence=[],
                ),
            )
            for other in feature['cases']['linux']:
                (root / other).mkdir(exist_ok=True)
            with patch.dict(os.environ, {'RESULTS': str(root)}):
                rows = report_mod.rows(fake_report, feature, 'linux')
            by_case = {r['case']: r for r in rows}
            self.assertEqual(by_case['complete-open']['status'], 'FAIL')
            self.assertIn('complete-open/open-at-atspi.json', by_case['complete-open']['evidence'])


class CompleteDriverAndManifestTests(unittest.TestCase):
    def test_every_ocr_phase_recaptures_before_returning_evidence(self):
        driver = self.load_driver()
        requirements = {
            'open-at': ([r'Ada', r'Alan', r'Grace', r'Linus'], []),
            'open-at-a': ([r'Ada', r'Alan', r'Grace', r'Barbara'], [r'Linus', r'\bKen\b']),
            'pending-ready': ([r'release.?notes', r'login.?bug', r'design.?review', r'onboarding'], []),
            'closed-message-newline': ([r'Quill', r'Vesper'], []),
            'dialog-list-open': ([r'Ada', r'Alan', r'Grace', r'Linus'], []),
            'dialog-list-closed': ([], [r'Alan', r'Grace', r'Linus']),
        }
        info = dict(status_text='ready', message_bounds=[1,2,80,30], popup_box=[1,40,80,100])
        for phase, (present, absent) in requirements.items():
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as temporary:
                folder = Path(temporary)
                frames = iter([b'stale', b'fresh'])
                def crop(src, dst, box): Path(dst).write_bytes(Path(src).read_bytes())
                def ocr(engine, path, **kwargs):
                    self.assertEqual(kwargs['present'], present)
                    self.assertEqual(kwargs['absent'], absent)
                    self.assertGreater(kwargs['timeout'], 0)
                    if Path(path).read_bytes() == b'stale': raise AssertionError('OCR not ready')
                    return 'ready'
                with patch.object(driver, 'snapshot', return_value=[]), \
                     patch.object(driver, 'check_tree', return_value=info), \
                     patch.object(driver, 'capture_window', side_effect=lambda pid,path,**kw: Path(path).write_bytes(next(frames))) as captures, \
                     patch.object(driver, 'crop_for_ocr', side_effect=crop), \
                     patch.object(driver, 'check_ocr', side_effect=ocr), redirect_stdout(io.StringIO()):
                    _, _, shot = driver.observe(123, folder, phase, timeout=1)
                self.assertEqual(captures.call_count, 2)
                self.assertEqual(shot.read_bytes(), b'fresh')
                self.assertEqual((folder / f'{phase}-before-frame.png').read_bytes(), b'stale')

    def test_readiness_ocr_timeout_is_bounded_and_propagates_for_recapture(self):
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / 'crop.png'
            error = subprocess.TimeoutExpired(['tesseract'], .25)
            with patch('checks.subprocess.check_output', side_effect=error) as call:
                with self.assertRaises(subprocess.TimeoutExpired):
                    check_ocr('tesseract', image, present=['Quill'], timeout=.25)
            self.assertEqual(call.call_count, 1)
            self.assertEqual(call.call_args.kwargs['timeout'], .25)

    def load_driver(self):
        atspi = SimpleNamespace(
            init=lambda: None,
            StateType=SimpleNamespace(FOCUSED=1, SELECTED=2, MULTI_LINE=3, SINGLE_LINE=4, EXPANDED=5),
            RelationType=SimpleNamespace(CONTROLLER_FOR=1),
        )
        repository = SimpleNamespace(Atspi=atspi, GLib=SimpleNamespace(Error=RuntimeError))
        gi_mod = SimpleNamespace(require_version=lambda *_: None, repository=repository)
        with patch.dict(sys.modules, {'gi': gi_mod, 'gi.repository': repository}):
            spec = importlib.util.spec_from_file_location(
                'text_completion_linux_atspi',
                REPO / 'features/text-completion/linux-atspi.py',
            )
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        return mod

    def test_click_never_uses_mousemove_sync(self):
        driver = self.load_driver()
        calls = []
        with patch.object(driver, 'window_box', return_value=('42', 100, 20, 1024, 760)), \
             patch.object(driver, 'command', side_effect=lambda *args, **kw: calls.append(args)):
            driver.click_point(123, 200, 300)
        for cmd in calls:
            if cmd[:2] == ('xdotool', 'mousemove'):
                self.assertNotIn('--sync', cmd)
        self.assertIn(('xdotool', 'mousemove', '300', '320', 'click', '1'), calls)

    def test_pending_immediate_uses_cached_window_box_and_detects_early_list(self):
        driver = self.load_driver()
        good = make_tree('linux', msg_value='#', msg_focused=True, status='closed')
        early = make_tree(
            'linux',
            msg_value='#',
            status='4 items',
            list_owner='message',
            list_items=THREADS,
            selected_index=0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cached_calls = []

            def fake_snap(pid, cached_box=None):
                cached_calls.append(cached_box)
                return good

            with redirect_stdout(io.StringIO()), \
                 patch.object(driver, 'snapshot', side_effect=fake_snap), \
                 patch.object(driver, 'capture_window', lambda pid, out: Path(out).write_bytes(b'')):
                driver.observe_pending_immediate(123, tmp_path, ('42', 0, 0, 1024, 760))
            self.assertEqual(cached_calls, [('42', 0, 0, 1024, 760)])

            with patch.object(driver, 'snapshot', return_value=early), \
                 self.assertRaises(AssertionError):
                driver.observe_pending_immediate(123, tmp_path, ('42', 0, 0, 1024, 760))

    def test_manifest_and_scripts_invariants(self):
        manifest = json.loads((REPO / 'features/text-completion/feature.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['commit'], PIN)
        self.assertEqual(manifest['tour'], 'TEXT_AREA_TOUR')
        self.assertEqual(manifest['lifecycle'], 'text_area_tour')
        self.assertEqual(manifest['lifecycle_trace_targets'],
                         ['yard_ui::text_input::completion', 'yard_ui::text_area'])
        self.assertEqual(manifest['issues'], {'linux': 0, 'windows': 0})
        self.assertTrue(manifest['check_trace_errors'])
        expected = [
            'complete-open',
            'complete-keys',
            'complete-pending',
            'complete-closed-keys',
            'complete-dialog',
        ]
        self.assertEqual(manifest['cases']['linux'], expected)
        self.assertEqual(manifest['cases']['windows'], expected)

        ps_bytes = (REPO / 'features/text-completion/windows.ps1').read_bytes()
        self.assertTrue(all(b < 128 for b in ps_bytes), 'windows.ps1 must stay pure ASCII')


if __name__ == '__main__':
    unittest.main()
