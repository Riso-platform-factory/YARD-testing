"""Unit tests for #84 text-area-grow native tree, PNG/OCR, driver, report, and trace checks."""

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
    DRAG_CASE,
    DRAG_LINES,
    FILL_10_LINES,
    FILL_NAME,
    GROW_LIMIT_EXTRA_LINE,
    GROW_LIMIT_SIX_LINES,
    GROW_LIMIT_TAIL_APPEND,
    GROW_SEND_BUTTON_LINES,
    GROW_SEND_CONFIRM_LINES,
    GROW_TYPE_LINES,
    GROW_WIDTH_LONG_LINE,
    MESSAGE_NAME,
    NARROW_NAME,
    NOTES_NAME,
    OCR_TIMEOUT_EXIT,
    PRIVACY_SENTINELS,
    SEND_NAME,
    WIDE_NAME,
    check_ocr,
    check_tree,
    crop_for_ocr,
    diff_images,
    notes_plan_from_initial,
    parse_rows_status,
    read_png,
    trace_check,
    write_png,
)

REPO = Path(__file__).resolve().parents[2]
PIN = 'f1634e30f8105c97959d2188b8b17f71fc608090'


def make_roles(system):
    if system == 'linux':
        return dict(
            window='frame',
            heading='heading',
            edit='text',
            button='push button',
            status='status bar',
        )
    return dict(
        window='ControlType.Window',
        heading='ControlType.Text',
        edit='ControlType.Edit',
        button='ControlType.Button',
        status='ControlType.StatusBar',
    )


def make_tree(
    system='linux',
    *,
    win_bounds=(0, 0, 1024, 720),
    msg_value='',
    msg_doc=None,
    msg_bounds=(64, 150, 520, 23),
    msg_focused=False,
    notes_value='',
    notes_doc=None,
    notes_bounds=None,
    notes_focused=False,
    status='Rows: 1',
    scroll_y=0,
    has_text_iface=True,
    has_value_pattern=True,
    has_text_pattern=True,
):
    roles = make_roles(system)
    windows = system == 'windows'
    wx, wy, ww, wh = win_bounds
    mx, my, mw, mh = msg_bounds
    my = my - scroll_y
    send_y = my + mh + 16
    fill_y = send_y + 36
    status_y = fill_y + 36
    notes_heading_y = status_y + 32
    if notes_bounds is None:
        nx, ny, nw, nh = mx, notes_heading_y + 28, mw, 46
    else:
        nx, ny, nw, nh = notes_bounds
        ny = ny - scroll_y

    rows = []

    def add(name, role, parent=None, **kw):
        row = dict(
            id=len(rows),
            parent=parent,
            name=name,
            description='',
            role=role,
            focused=False,
            selected=False,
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
            row.update(has_text_iface=(role in (roles['heading'], roles['status'])))
        row.update(kw)
        rows.append(row)
        return row['id']

    win = add(
        'yard',
        roles['window'],
        bounds=[wx, wy, ww, wh],
        client_bounds=[wx, wy, ww, wh],
    )
    # Include SectionHeader headings with the exact same accessible names as Message and Notes
    # so tests prove we never collide with headings when finding the text areas.
    add(MESSAGE_NAME, roles['heading'], win, bounds=[mx, my - 28, mw, 22])
    msg_extra = dict(
        focused=msg_focused,
        value=msg_value,
        text=msg_value,
        bounds=[mx, my, mw, mh],
    )
    if windows:
        msg_extra.update(
            has_value_pattern=has_value_pattern,
            has_text_pattern=has_text_pattern,
            document_text=msg_value if msg_doc is None else msg_doc,
        )
    else:
        msg_extra.update(has_text_iface=has_text_iface)
    add(MESSAGE_NAME, roles['edit'], win, **msg_extra)

    add(SEND_NAME, roles['button'], win, bounds=[mx, send_y, 72, 28])
    add(FILL_NAME, roles['button'], win, bounds=[mx, fill_y, 110, 28])
    add(NARROW_NAME, roles['button'], win, bounds=[mx + 120, fill_y, 76, 28])
    add(WIDE_NAME, roles['button'], win, bounds=[mx + 206, fill_y, 64, 28])
    add(status, roles['status'], win, bounds=[mx, status_y, 200, 20])

    add(NOTES_NAME, roles['heading'], win, bounds=[nx, notes_heading_y, nw, 22])
    notes_extra = dict(
        focused=notes_focused,
        value=notes_value,
        text=notes_value,
        bounds=[nx, ny, nw, nh],
    )
    if windows:
        notes_extra.update(
            has_value_pattern=has_value_pattern,
            has_text_pattern=has_text_pattern,
            document_text=notes_value if notes_doc is None else notes_doc,
        )
    else:
        notes_extra.update(has_text_iface=has_text_iface)
    add(NOTES_NAME, roles['edit'], win, **notes_extra)
    return rows


def write_trace_and_log(case_dir, records, *, log_extra='', stdout_text='', stderr_text=''):
    logs = Path(case_dir) / 'home/logs'
    logs.mkdir(parents=True, exist_ok=True)
    (logs / 'lifecycle.jsonl').write_text(
        ''.join(json.dumps(r) + '\n' for r in records),
        encoding='utf-8',
    )
    base_log = '2026-12-20T12:00:00+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n'
    (logs / 'yard.log').write_text(base_log + log_extra, encoding='utf-8')
    if stdout_text:
        (Path(case_dir) / 'stdout.log').write_text(stdout_text, encoding='utf-8')
    if stderr_text:
        (Path(case_dir) / 'stderr.log').write_text(stderr_text, encoding='utf-8')


def height_line(rows, *, group=1, level='TRACE', target='yard_ui::text_area', fields=None):
    return dict(
        kind='line',
        t=1000,
        group=group,
        level=level,
        target=target,
        message='text-area-height',
        fields={'rows': rows} if fields is None else fields,
    )


def grp(gid, name, **fields):
    return dict(kind='group-start', t=1000, id=gid, name=name, fields=fields)


class GrowTreeTests(unittest.TestCase):
    def test_parse_rows_status(self):
        self.assertEqual(parse_rows_status('Rows: 1'), (1, False))
        self.assertEqual(parse_rows_status('Rows: 6'), (6, False))
        self.assertEqual(parse_rows_status('Rows: 6, scrolling'), (6, True))
        for bad in ('', 'Rows:', 'Rows: abc', 'Rows: 6, extra', '6 rows'):
            with self.subTest(bad=bad), self.assertRaises(AssertionError):
                parse_rows_status(bad)

    def test_initial_and_a11y_interface_checks(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                rows = make_tree(system)
                info = check_tree(rows, 'initial')
                self.assertEqual(info['status_text'], 'Rows: 1')

                # Notes must start taller than Message (min=2 vs min=1).
                bad_notes = make_tree(system, notes_bounds=(64, 300, 520, 23))
                with self.assertRaisesRegex(AssertionError, 'taller than Message'):
                    check_tree(bad_notes, 'initial')

                # Non-empty initial value fails.
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, msg_value='stale'), 'initial')

                if system == 'linux':
                    with self.assertRaisesRegex(AssertionError, 'AT-SPI Text interface'):
                        check_tree(make_tree(system, has_text_iface=False), 'initial')
                else:
                    with self.assertRaisesRegex(AssertionError, 'ValuePattern'):
                        check_tree(make_tree(system, has_value_pattern=False), 'initial')
                    with self.assertRaisesRegex(AssertionError, 'TextPattern'):
                        check_tree(make_tree(system, has_text_pattern=False), 'initial')
                    with self.assertRaisesRegex(AssertionError, 'document_text mismatch'):
                        check_tree(make_tree(system, msg_value='abc', msg_doc='xyz'), 'initial')

    def test_grow_type_phases_and_mutations(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                init = make_tree(system, msg_bounds=(64, 150, 520, 23))
                line1 = make_tree(
                    system,
                    msg_value=GROW_TYPE_LINES[0],
                    msg_bounds=(64, 150, 520, 23),
                    msg_focused=True,
                    status='Rows: 1',
                )
                line2 = make_tree(
                    system,
                    msg_value='\n'.join(GROW_TYPE_LINES[:2]),
                    msg_bounds=(64, 150, 520, 46),
                    msg_focused=True,
                    status='Rows: 2',
                )
                line3 = make_tree(
                    system,
                    msg_value='\n'.join(GROW_TYPE_LINES),
                    msg_bounds=(64, 150, 520, 69),
                    msg_focused=True,
                    status='Rows: 3',
                )
                check_tree(line1, 'type-line-1', refs={'initial': init})
                check_tree(line2, 'type-line-2', refs={'initial': init})
                res = check_tree(line3, 'type-line-3', refs={'initial': init, 'line-2': line2})
                self.assertEqual((res['step1'], res['step2']), (23, 23))

                # Uneven step fails.
                bad_step = make_tree(
                    system,
                    msg_value='\n'.join(GROW_TYPE_LINES),
                    msg_bounds=(64, 150, 520, 82),
                    status='Rows: 3',
                )
                with self.assertRaisesRegex(AssertionError, 'uniform one-row growth'):
                    check_tree(bad_step, 'type-line-3', refs={'initial': init, 'line-2': line2})

                # Missing status update fails.
                bad_status = make_tree(
                    system,
                    msg_value='\n'.join(GROW_TYPE_LINES),
                    msg_bounds=(64, 150, 520, 69),
                    status='Rows: 2',
                )
                with self.assertRaisesRegex(AssertionError, 'Rows: 3'):
                    check_tree(bad_status, 'type-line-3', refs={'initial': init, 'line-2': line2})

    def test_grow_limit_phases_and_mutations(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                init = make_tree(system, msg_bounds=(64, 150, 520, 23))
                filled = make_tree(
                    system,
                    msg_value='\n'.join(FILL_10_LINES),
                    msg_bounds=(64, 150, 520, 138),
                    status='Rows: 6, scrolling',
                )
                typed_end = make_tree(
                    system,
                    msg_value='\n'.join(FILL_10_LINES) + GROW_LIMIT_TAIL_APPEND + '\n' + GROW_LIMIT_EXTRA_LINE,
                    msg_bounds=(64, 150, 520, 138),
                    msg_focused=True,
                    status='Rows: 6, scrolling',
                )
                cleared = make_tree(system, msg_bounds=(64, 150, 520, 23), status='Rows: 1')
                six = make_tree(
                    system,
                    msg_value='\n'.join(GROW_LIMIT_SIX_LINES),
                    msg_bounds=(64, 150, 520, 138),
                    msg_focused=True,
                    status='Rows: 6',
                )
                check_tree(filled, 'limit-filled', refs={'initial': init})
                check_tree(typed_end, 'limit-typed-end', refs={'filled': filled})
                check_tree(cleared, 'limit-cleared', refs={'initial': init})
                check_tree(six, 'limit-six', refs={'initial': init, 'filled': filled})

                # Growing past 6 rows when typing at end must fail.
                grew_past = make_tree(
                    system,
                    msg_value='\n'.join(FILL_10_LINES) + GROW_LIMIT_TAIL_APPEND + '\n' + GROW_LIMIT_EXTRA_LINE,
                    msg_bounds=(64, 150, 520, 161),
                    status='Rows: 6, scrolling',
                )
                with self.assertRaisesRegex(AssertionError, 'must not change height'):
                    check_tree(grew_past, 'limit-typed-end', refs={'filled': filled})

                # Fill height disagreeing with 6-row height must fail.
                wrong_six = make_tree(
                    system,
                    msg_value='\n'.join(GROW_LIMIT_SIX_LINES),
                    msg_bounds=(64, 150, 520, 115),
                    status='Rows: 6',
                )
                with self.assertRaisesRegex(AssertionError, 'must match 6 typed lines height'):
                    check_tree(wrong_six, 'limit-six', refs={'initial': init, 'filled': filled})

                # Missing ", scrolling" after Fill 10 lines fails.
                no_scroll = make_tree(
                    system,
                    msg_value='\n'.join(FILL_10_LINES),
                    msg_bounds=(64, 150, 520, 138),
                    status='Rows: 6',
                )
                with self.assertRaisesRegex(AssertionError, 'Rows: 6, scrolling'):
                    check_tree(no_scroll, 'limit-filled', refs={'initial': init})

    def test_grow_send_phases(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                init = make_tree(system, msg_bounds=(64, 150, 520, 23))
                before_btn = make_tree(
                    system,
                    msg_value='\n'.join(GROW_SEND_BUTTON_LINES),
                    msg_bounds=(64, 150, 520, 69),
                    status='Rows: 3',
                )
                after = make_tree(system, msg_bounds=(64, 150, 520, 23), status='Rows: 1')
                before_cfm = make_tree(
                    system,
                    msg_value='\n'.join(GROW_SEND_CONFIRM_LINES),
                    msg_bounds=(64, 150, 520, 69),
                    status='Rows: 3',
                )
                check_tree(before_btn, 'send-before-button', refs={'initial': init})
                check_tree(after, 'send-after-button', refs={'initial': init})
                check_tree(before_cfm, 'send-before-confirm', refs={'initial': init})
                check_tree(after, 'send-after-confirm', refs={'initial': init})

                # Staying tall after Send fails.
                stuck = make_tree(system, msg_bounds=(64, 150, 520, 69), status='Rows: 1')
                with self.assertRaisesRegex(AssertionError, 'return Message to 1 row'):
                    check_tree(stuck, 'send-after-confirm', refs={'initial': init})

    def test_grow_width_phases_and_mutations(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                init = make_tree(system, msg_bounds=(64, 150, 520, 23))
                wide_before = make_tree(
                    system,
                    msg_value=GROW_WIDTH_LONG_LINE,
                    msg_bounds=(64, 150, 520, 69),
                    status='Rows: 3',
                )
                narrow = make_tree(
                    system,
                    msg_value=GROW_WIDTH_LONG_LINE,
                    msg_bounds=(64, 150, 328, 115),
                    status='Rows: 5',
                )
                wide_after = make_tree(
                    system,
                    msg_value=GROW_WIDTH_LONG_LINE,
                    msg_bounds=(64, 150, 520, 69),
                    status='Rows: 3',
                )
                check_tree(wide_before, 'width-wide-before', refs={'initial': init})
                check_tree(narrow, 'width-narrow', refs={'wide-before': wide_before})
                check_tree(wide_after, 'width-wide-after', refs={'wide-before': wide_before})

                # Narrow scrolling past 6 rows (Rows: 6, scrolling) is also valid when wide is <= 5.
                narrow_scroll = make_tree(
                    system,
                    msg_value=GROW_WIDTH_LONG_LINE,
                    msg_bounds=(64, 150, 328, 138),
                    status='Rows: 6, scrolling',
                )
                check_tree(narrow_scroll, 'width-narrow', refs={'wide-before': wide_before})

                # Narrow without row growth fails.
                flat_narrow = make_tree(
                    system,
                    msg_value=GROW_WIDTH_LONG_LINE,
                    msg_bounds=(64, 150, 328, 69),
                    status='Rows: 3',
                )
                with self.assertRaisesRegex(AssertionError, 'more rows than Wide'):
                    check_tree(flat_narrow, 'width-narrow', refs={'wide-before': wide_before})

                # Wide not shrinking back fails.
                stuck_wide = make_tree(
                    system,
                    msg_value=GROW_WIDTH_LONG_LINE,
                    msg_bounds=(64, 150, 520, 115),
                    status='Rows: 3',
                )
                with self.assertRaisesRegex(AssertionError, 'shrink Message back'):
                    check_tree(stuck_wide, 'width-wide-after', refs={'wide-before': wide_before})

    def test_grow_notes_plan_grown_and_wheel_scroll(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                win = (0, 0, 1024, 720) if system == 'linux' else (40, 20, 1024, 700)
                init = make_tree(system, win_bounds=win, msg_bounds=(64, win[1] + 150, 520, 23))
                plan = notes_plan_from_initial(init)
                self.assertGreaterEqual(plan['total_lines'], 20)
                self.assertEqual(plan['line_h'], 23)
                self.assertEqual(len(plan['lines']), plan['total_lines'])
                self.assertTrue(plan['last_line'].startswith('CairnEnd '))

                init_ny = next(r for r in init if r['name'] == NOTES_NAME and r['role'] in ('text', 'ControlType.Edit'))['bounds'][1]
                grown_h = plan['total_lines'] * 23
                # Card scrolls down so caret bottom lands inside win_bottom - 12.
                win_bottom = win[1] + win[3]
                scroll_down = (init_ny + grown_h) - (win_bottom - 12)
                self.assertGreater(scroll_down, 100)

                grown = make_tree(
                    system,
                    win_bounds=win,
                    msg_bounds=(64, win[1] + 150, 520, 23),
                    notes_value='\n'.join(plan['lines']),
                    notes_bounds=(64, init_ny, 520, grown_h),
                    notes_focused=True,
                    scroll_y=scroll_down,
                )
                info = check_tree(grown, 'notes-grown', refs={'initial': init}, plan=plan)
                self.assertGreaterEqual(info['wheel_y'], win[1] + 92)
                self.assertLessEqual(info['wheel_y'], win_bottom - 20)

                # If card did NOT scroll (caret below window), notes-grown must fail.
                unscrolled = make_tree(
                    system,
                    win_bounds=win,
                    msg_bounds=(64, win[1] + 150, 520, 23),
                    notes_value='\n'.join(plan['lines']),
                    notes_bounds=(64, init_ny, 520, grown_h),
                    notes_focused=True,
                    scroll_y=0,
                )
                with self.assertRaisesRegex(AssertionError, 'CardScroll must scroll down'):
                    check_tree(unscrolled, 'notes-grown', refs={'initial': init}, plan=plan)

                # If Notes capped at 6 rows, notes-grown must fail.
                capped = make_tree(
                    system,
                    win_bounds=win,
                    msg_bounds=(64, win[1] + 150, 520, 23),
                    notes_value='\n'.join(plan['lines']),
                    notes_bounds=(64, init_ny, 520, 138),
                    notes_focused=True,
                    scroll_y=120,
                )
                with self.assertRaisesRegex(AssertionError, 'keep growing'):
                    check_tree(capped, 'notes-grown', refs={'initial': init}, plan=plan)

                # Wheel up scrolls card back toward top.
                scrolled = make_tree(
                    system,
                    win_bounds=win,
                    msg_bounds=(64, win[1] + 150, 520, 23),
                    notes_value='\n'.join(plan['lines']),
                    notes_bounds=(64, init_ny, 520, grown_h),
                    notes_focused=True,
                    scroll_y=max(0, scroll_down - 140),
                )
                check_tree(scrolled, 'notes-scrolled', refs={'notes-grown': grown})

                # No scroll movement after wheel fails.
                with self.assertRaisesRegex(AssertionError, 'scroll the card up'):
                    check_tree(grown, 'notes-scrolled', refs={'notes-grown': grown})


class GrowImageAndOcrTests(unittest.TestCase):
    def test_crop_for_ocr_light_and_dark_inversion_and_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src_light = tmp / 'light.png'
            src_dark = tmp / 'dark.png'
            w, h = 40, 30
            light_bg = bytes((245, 245, 245))
            light_fg = bytes((20, 20, 20))
            rows_light = [light_bg * w for _ in range(h)]
            rows_light[15] = light_bg * 12 + light_fg * 10 + light_bg * 18
            write_png(src_light, w, h, rows_light)

            dark_bg = bytes((30, 34, 42))
            dark_fg = bytes((230, 235, 240))
            rows_dark = [dark_bg * w for _ in range(h)]
            rows_dark[15] = dark_bg * 12 + dark_fg * 10 + dark_bg * 18
            write_png(src_dark, w, h, rows_dark)

            out_light = tmp / 'light-crop.png'
            out_dark = tmp / 'dark-crop.png'
            cw, ch = crop_for_ocr(src_light, out_light, [110, 210, 20, 12], origin=(100, 200), scale=2, padding=8)
            self.assertEqual((cw, ch), ((20 + 16) * 2, (12 + 16) * 2))

            crop_for_ocr(src_dark, out_dark, [110, 210, 20, 12], origin=(100, 200), scale=2, padding=8)
            _, _, c_dark, r_dark = read_png(out_dark)
            # Dark background (30, 34, 42) must invert to bright paper (225, 221, 213).
            self.assertEqual(tuple(r_dark[0][:c_dark]), (225, 221, 213))

            changed = diff_images(src_light, src_dark, min_changed=100)
            self.assertEqual(changed, w * h)
            with self.assertRaisesRegex(AssertionError, 'changed pixels'):
                diff_images(src_light, src_light, min_changed=1)

    def test_check_ocr_present_absent_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / 'crop.png'
            write_png(img, 4, 4, [b'\xff' * 12] * 4)
            with patch('checks.subprocess.check_output', return_value='Line 10 tailmark\nEndcap 11\n'):
                out = check_ocr('tesseract', img, present=[r'Line\s*10', r'Endcap'], absent=[r'Line\s*1\b'])
                self.assertIn('Endcap 11', out)
            with patch('checks.subprocess.check_output', return_value='Line 1\nLine 2\n'), \
                 self.assertRaisesRegex(AssertionError, 'OCR mismatch'):
                check_ocr('tesseract', img, present=[r'Line\s*10'], absent=[r'Line\s*1\b'])
            timeout = subprocess.TimeoutExpired(['tesseract'], 30)
            with patch('checks.subprocess.check_output', side_effect=timeout):
                with self.assertRaises(SystemExit) as err:
                    check_ocr('tesseract', img, present=['Line'])
                self.assertEqual(err.exception.code, OCR_TIMEOUT_EXIT)


class GrowTracePrivacyAndReportTests(unittest.TestCase):
    def test_drag_requires_real_selection_stationary_card_and_no_drag_scroll(self):
        warning = dict(kind='line', group=1, level='WARN', target='test', message='warning', fields={})
        records = [grp(1, 'text-area-tour-init'), grp(2, 'app-running'),
                   height_line(4, group=2), warning, dict(warning, level='ERROR')]
        for system, suffix in [('linux', 'atspi'), ('windows', 'uia')]:
            rows = make_tree(system, notes_value='\n'.join(DRAG_LINES), notes_focused=True,
                             notes_bounds=(64, 350, 520, 92))
            rows.append(dict(name='Text area', role=make_roles(system)['heading'], bounds=[64, 90, 75, 20]))
            before = f'before-drag-{suffix}.json'
            after = f'after-drag-{suffix}.json'
            files = {before: json.dumps(rows), after: json.dumps(rows), 'drag-length.txt': '32'}
            self.run_trace(DRAG_CASE, records, extra_files=files, os_name=system)
            rows[-1]['bounds'][1] += 4
            for evidence, extra in [
                ({after: json.dumps(rows)}, []),
                ({'drag-length.txt': '0'}, []),
                ({}, [dict(kind='line', group=2, message='text area drag scroll', level='TRACE')]),
                ({}, [dict(warning, group=2)]),
                ({}, [dict(warning, group=2, level='ERROR')]),
            ]:
                with self.subTest(system=system, extra=extra), self.assertRaises((ValueError, AssertionError)):
                    self.run_trace(DRAG_CASE, records + extra, extra_files={**files, **evidence}, os_name=system)

    def run_trace(self, slug, records, **kw):
        os_name = kw.pop('os_name', 'linux')
        extra_files = kw.pop('extra_files', {})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_dir = root / f'grow-{slug}'
            write_trace_and_log(case_dir, records, **kw)
            for name, content in extra_files.items():
                (case_dir / name).write_text(content, encoding='utf-8')
            with patch.dict(os.environ, {'RESULTS': str(root)}):
                trace_check(case_dir, slug, os_name=os_name)

    def test_grow_type_trace_requires_rows_2_and_3_after_edit(self):
        # Startup emits Message rows=1 and Notes rows=2 BEFORE first edit.
        valid = [
            grp(1, 'text-area-tour-init'),
            height_line(1),
            height_line(2),
            grp(2, 'text-area-edit', kind='type'),
            grp(3, 'text-area-edit', kind='newline'),
            height_line(2),
            grp(4, 'text-area-edit', kind='type'),
            grp(5, 'text-area-edit', kind='newline'),
            height_line(3),
            grp(6, 'text-area-edit', kind='type'),
        ]
        self.run_trace('type', valid)

        # Startup Notes rows=2 must NOT mask a missing rows=2 after edit!
        missing_row2 = [r for i, r in enumerate(valid) if i != 5]
        with self.assertRaisesRegex(AssertionError, r'\[2, 3\]'):
            self.run_trace('type', missing_row2)

        # Wrong level (DEBUG instead of TRACE) fails.
        wrong_level = copy.deepcopy(valid)
        wrong_level[5]['level'] = 'DEBUG'
        with self.assertRaisesRegex(AssertionError, 'TRACE level'):
            self.run_trace('type', wrong_level)

        # Extra text field on text-area-height fails.
        extra_field = copy.deepcopy(valid)
        extra_field[5]['fields'] = {'rows': 2, 'text': 'secret'}
        with self.assertRaisesRegex(AssertionError, 'carry only'):
            self.run_trace('type', extra_field)

    def test_grow_limit_trace(self):
        valid = [
            grp(1, 'text-area-tour-init'),
            height_line(1),
            height_line(2),
            grp(2, 'text-area-tour-fill'),
            grp(3, 'text-area-set'),
            height_line(6),
            grp(4, 'text-area-edit', kind='type'),
            grp(5, 'text-area-edit', kind='newline'),
            grp(6, 'text-area-tour-send'),
            grp(7, 'text-area-set'),
            height_line(1),
            grp(8, 'text-area-edit', kind='newline'),
            height_line(2),
            height_line(6),
        ]
        self.run_trace('limit', valid)

        # Typing past 6 rows emitting rows=7 must fail.
        grew_past = list(valid)
        grew_past.insert(8, height_line(7))
        with self.assertRaisesRegex(AssertionError, 'rows=6'):
            self.run_trace('limit', grew_past)

    def test_grow_send_trace(self):
        valid = [
            grp(1, 'text-area-tour-init'),
            height_line(1),
            height_line(2),
            grp(2, 'text-area-edit', kind='newline'),
            height_line(2),
            height_line(3),
            grp(3, 'text-area-tour-send'),
            grp(4, 'text-area-set'),
            height_line(1),
            grp(5, 'text-area-edit', kind='newline'),
            height_line(2),
            height_line(3),
            grp(6, 'text-area-confirm'),
            grp(7, 'text-area-tour-send'),
            grp(8, 'text-area-set'),
            height_line(1),
        ]
        self.run_trace('send', valid)

        # Missing confirm group fails.
        no_confirm = [r for r in valid if r.get('name') != 'text-area-confirm']
        with self.assertRaisesRegex(AssertionError, 'text-area-confirm'):
            self.run_trace('send', no_confirm)

        # Missing height=1 reset after confirm fails.
        no_reset = valid[:-1]
        with self.assertRaisesRegex(AssertionError, 'rows=1'):
            self.run_trace('send', no_reset)

    def test_grow_width_trace(self):
        wide_snap = make_tree('linux', msg_value=GROW_WIDTH_LONG_LINE, msg_bounds=(64, 150, 520, 69), status='Rows: 3')
        narrow_snap = make_tree('linux', msg_value=GROW_WIDTH_LONG_LINE, msg_bounds=(64, 150, 328, 115), status='Rows: 5')
        valid = [
            grp(1, 'text-area-tour-init'),
            height_line(1),
            height_line(2),
            grp(2, 'text-area-edit', kind='type'),
            height_line(2),
            height_line(3),
            grp(3, 'text-area-tour-width', narrow=True),
            height_line(5),
            grp(4, 'text-area-tour-width', narrow=False),
            height_line(3),
        ]
        snaps = {
            'wide-before-atspi.json': json.dumps(wide_snap),
            'narrow-atspi.json': json.dumps(narrow_snap),
        }
        self.run_trace('width', valid, extra_files=snaps)

        # Wrong return row count fails.
        bad_return = copy.deepcopy(valid)
        bad_return[-1]['fields']['rows'] = 4
        with self.assertRaisesRegex(AssertionError, 'return to 3'):
            self.run_trace('width', bad_return, extra_files=snaps)

    def test_grow_notes_trace(self):
        plan = {'total_lines': 24, 'line_h': 23, 'lines': [], 'last_line': 'CairnEnd 24'}
        valid = [
            grp(1, 'text-area-tour-init'),
            height_line(1),
            height_line(2),
            grp(2, 'text-area-edit', kind='type'),
            # First newline moves 1 -> 2 lines while Notes min_rows=2 keeps shown rows at 2.
            grp(3, 'text-area-edit', kind='newline'),
        ]
        gid = 4
        for row in range(3, 25):
            valid.append(grp(gid, 'text-area-edit', kind='newline'))
            gid += 1
            valid.append(height_line(row))
        self.run_trace('notes', valid, extra_files={'notes-plan.json': json.dumps(plan)})

        # Capped at 6 rows fails.
        capped = [
            grp(1, 'text-area-tour-init'),
            height_line(1),
            height_line(2),
            grp(2, 'text-area-edit', kind='type'),
            *[grp(3 + i, 'text-area-edit', kind='newline') for i in range(23)],
            height_line(3),
            height_line(4),
            height_line(5),
            height_line(6),
        ]
        with self.assertRaisesRegex(AssertionError, 'no limit'):
            self.run_trace('notes', capped, extra_files={'notes-plan.json': json.dumps(plan)})

    def test_privacy_and_unexpected_warn_or_error_fail_in_every_stream(self):
        valid = [
            grp(1, 'text-area-tour-init'),
            height_line(1),
            height_line(2),
            grp(2, 'text-area-edit', kind='type'),
            grp(3, 'text-area-edit', kind='newline'),
            height_line(2),
            grp(4, 'text-area-edit', kind='newline'),
            height_line(3),
        ]
        for destination in ('yard.log', 'lifecycle', 'stdout', 'stderr'):
            with self.subTest(destination=destination):
                recs = copy.deepcopy(valid)
                kw = {}
                if destination == 'yard.log':
                    kw['log_extra'] = '2026-12-20T12:00:01+00:00 INFO [test] Quokka leaked\n'
                elif destination == 'lifecycle':
                    recs.append(dict(kind='line', t=2000, group=1, level='DEBUG', target='x', message='Bramble', fields={}))
                elif destination == 'stdout':
                    kw['stdout_text'] = 'Thistle\n'
                else:
                    kw['stderr_text'] = 'quokka\n'
                with self.assertRaisesRegex(AssertionError, 'Privacy check failed'):
                    self.run_trace('type', recs, **kw)

        # Unexpected WARN or ERROR fails.
        for level in ('WARN', 'ERROR'):
            with self.subTest(level=level):
                with self.assertRaises(AssertionError):
                    self.run_trace(
                        'type',
                        valid,
                        log_extra=f'2026-12-20T12:00:01+00:00 {level} [yard_ui::text_area] unexpected {level}\n',
                    )

    def test_windows_yard2_known_close_issue_allowed_and_unclosed_rejected(self):
        err_msg = 'handling active status change for window WindowId(1v1): window not found'
        yard2_log = (
            '2026-12-20T12:00:05+00:00 ERROR [crates/gpui/src/window.rs:2474] '
            + err_msg + '\n'
        )
        base = [
            grp(1, 'text-area-tour-init'),
            grp(10, 'app-running'),
            height_line(1, group=10),
            height_line(2, group=10),
            grp(2, 'text-area-edit', kind='type'),
            height_line(2, group=10),
            grp(3, 'text-area-tour-width', narrow=True),
            height_line(4, group=10),
            grp(4, 'text-area-tour-width', narrow=False),
            height_line(2, group=10),
        ]
        after_close = base + [
            dict(kind='group-start', t=4_500_000, id=20, parent=10, name='window-close', fields={'window': 4294967297}),
            dict(kind='group-end', t=4_505_000, id=20, outcome='success'),
            dict(kind='line', t=4_510_000, group=10, level='ERROR', target='gpui::window', message=err_msg, fields={}),
            dict(kind='group-start', t=4_520_000, id=21, parent=None, name='app-shutdown', fields={}),
            dict(kind='group-end', t=4_530_000, id=21, outcome='success'),
            dict(kind='run-end', t=4_535_000),
        ]
        # Known YARD#2 at close on Windows passes through shared diagnostic_check.
        self.run_trace('width', after_close, os_name='windows', log_extra=yard2_log)

        # Without window-close/app-shutdown in lifecycle or stderr (e.g. truncated trace), must fail.
        with self.assertRaisesRegex(AssertionError, 'unexpected yard.log'):
            self.run_trace('width', base, os_name='windows', log_extra=yard2_log)

    def test_report_summarizes_evidence_and_fails_on_bad_trace(self):
        spec = importlib.util.spec_from_file_location(
            'text_area_grow_report', REPO / 'features/text-area-grow/report.py'
        )
        report_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report_mod)
        feature = json.loads((REPO / 'features/text-area-grow/feature.json').read_text(encoding='utf-8'))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Only create grow-type with an invalid trace (missing height events) and valid json evidence.
            case_dir = root / 'grow-type'
            write_trace_and_log(case_dir, [grp(1, 'text-area-tour-init')])
            (case_dir / 'initial-atspi.json').write_text('[]', encoding='utf-8')
            fake_report = SimpleNamespace(
                ROOT=root,
                read_case=lambda name, os_name: dict(
                    case=name,
                    status='PASS' if name == 'grow-type' else 'FAIL',
                    detail='ok' if name == 'grow-type' else 'failed',
                    evidence=[],
                ),
            )
            for other in feature['cases']['linux']:
                (root / other).mkdir(exist_ok=True)
            with patch.dict(os.environ, {'RESULTS': str(root)}):
                rows = report_mod.rows(fake_report, feature, 'linux')
            by_case = {r['case']: r for r in rows}
            self.assertEqual(by_case['grow-type']['status'], 'FAIL')
            self.assertIn('grow-type/initial-atspi.json', by_case['grow-type']['evidence'])


class GrowLinuxDriverAndManifestTests(unittest.TestCase):
    def test_readiness_ocr_uses_supplied_budget_without_infrastructure_retries(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder)/'caret.png'
            with patch('checks.subprocess.check_output', return_value='CairnEnd') as read:
                self.assertEqual(check_ocr('ocr',image,present=[r'CairnEnd'],timeout=.25),'CairnEnd')
                self.assertEqual(read.call_args.kwargs['timeout'],.25)
                self.assertEqual(read.call_count,1)
            with patch('checks.subprocess.check_output', side_effect=subprocess.TimeoutExpired('ocr',.25)) as read:
                with self.assertRaises(subprocess.TimeoutExpired):
                    check_ocr('ocr',image,present=[r'CairnEnd'],timeout=.25)
                self.assertEqual(read.call_count,1)

    def load_driver(self):
        atspi = SimpleNamespace(init=lambda: None)
        repository = SimpleNamespace(Atspi=atspi, GLib=SimpleNamespace(Error=RuntimeError))
        gi_mod = SimpleNamespace(require_version=lambda *_: None, repository=repository)
        with patch.dict(sys.modules, {'gi': gi_mod, 'gi.repository': repository}):
            spec = importlib.util.spec_from_file_location(
                'text_area_grow_linux_atspi',
                REPO / 'features/text-area-grow/linux-atspi.py',
            )
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        return mod

    def test_click_and_wheel_never_use_mousemove_sync(self):
        driver = self.load_driver()
        calls = []
        with patch.object(driver, 'window_box', return_value=('42', 100, 20, 1024, 720)), \
             patch.object(driver, 'command', side_effect=lambda *args, **kw: calls.append(args)):
            driver.click_point(123, 200, 300)
            driver.click_point(123, 200, 300)
            with redirect_stdout(io.StringIO()):
                driver.wheel_at(123, 250, 400, direction='up', repeats=12)

        for cmd in calls:
            if cmd[:2] == ('xdotool', 'mousemove'):
                self.assertNotIn('--sync', cmd)
        self.assertIn(('xdotool', 'mousemove', '300', '320', 'click', '1'), calls)
        self.assertIn(
            ('xdotool', 'mousemove', '350', '420', 'click', '--repeat', '12', '--delay', '35', '4'),
            calls,
        )

    def test_observe_recaptures_stale_frame_before_returning_ocr_evidence(self):
        driver = self.load_driver()
        info = dict(status_text='Rows: 1', message_bounds=[10,20,80,20],
                    notes_bounds=[10,60,80,600], caret_crop=[10,550,80,90])
        for phase in ('type-line-3','limit-filled','limit-typed-end','notes-grown'):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as temporary:
                folder = Path(temporary)
                frames = iter([b'stale', b'fresh'])
                def capture(pid, path, **kwargs): Path(path).write_bytes(next(frames))
                def crop(src, dst, box): Path(dst).write_bytes(Path(src).read_bytes())
                def ocr(engine, path, **kwargs):
                    self.assertGreater(kwargs['timeout'],0)
                    self.assertLessEqual(kwargs['timeout'],1)
                    if Path(path).read_bytes() == b'stale': raise AssertionError('required text missing')
                    return 'fresh text'
                with patch.object(driver,'snapshot',return_value=[]), \
                     patch.object(driver,'check_tree',return_value=info), \
                     patch.object(driver,'capture_window',side_effect=capture) as shots, \
                     patch.object(driver,'crop_for_ocr',side_effect=crop), \
                     patch.object(driver,'check_ocr',side_effect=ocr) as read, redirect_stdout(io.StringIO()):
                    _, _, image = driver.observe(123,folder,phase,timeout=1)
                self.assertEqual(shots.call_count,2)
                self.assertEqual(image.read_bytes(),b'fresh')
                self.assertEqual((folder/f'{phase}-before-frame.png').read_bytes(),b'stale')
                if phase == 'notes-grown': self.assertEqual(read.call_args.kwargs['present'],[r'CairnEnd'])
                if phase == 'limit-filled': self.assertEqual(read.call_args.kwargs['absent'],[r'Line\s*10\b'])
                if phase == 'limit-typed-end': self.assertEqual(read.call_args.kwargs['absent'],[r'Line\s*1\b'])

    def test_observe_timeout_reports_tree_ahead_and_keeps_both_images(self):
        driver = self.load_driver()
        info = dict(status_text='Rows: 1',message_bounds=[10,20,80,20],
                    notes_bounds=[10,60,80,600],caret_crop=[10,550,80,90])
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            with patch.object(driver,'snapshot',return_value=[]), \
                 patch.object(driver,'check_tree',return_value=info), \
                 patch.object(driver,'capture_window',side_effect=lambda pid,path,**kw: Path(path).write_bytes(b'stale')), \
                 patch.object(driver,'crop_for_ocr'), \
                 patch.object(driver,'check_ocr',side_effect=AssertionError('CairnEnd missing')), \
                 self.assertRaisesRegex(AssertionError,'Screenshot stayed behind the accessibility tree'):
                driver.observe(123,folder,'notes-grown',timeout=.02)
            self.assertEqual((folder/'notes-grown.png').read_bytes(),b'stale')
            self.assertEqual((folder/'notes-grown-before-frame.png').read_bytes(),b'stale')
            self.assertTrue((folder/'notes-grown-atspi.json').exists())

    def test_grow_limit_performs_zero_pointer_motion_after_fill_click(self):
        driver = self.load_driver()
        init = make_tree('linux', msg_bounds=(64, 150, 520, 23))
        filled = make_tree(
            'linux',
            msg_value='\n'.join(FILL_10_LINES),
            msg_bounds=(64, 150, 520, 138),
            status='Rows: 6, scrolling',
        )
        events = []

        def fake_command(*args, **kw):
            events.append(args)
            return ''

        # Simulate clicking Fill 10 lines then immediately observing limit-filled.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            snaps = iter([init, filled])
            with redirect_stdout(io.StringIO()), \
                 patch.object(driver, 'window_box', return_value=('42', 100, 20, 1024, 720)), \
                 patch.object(driver, 'snapshot', side_effect=lambda _: next(snaps)), \
                 patch.object(driver, 'command', side_effect=fake_command), \
                 patch.object(driver, 'crop_for_ocr'), \
                 patch.object(driver, 'check_ocr'):
                driver.click_button(123, FILL_NAME)
                after_click_index = len(events)
                driver.observe(123, tmp_path, 'limit-filled', shot_name='filled-10', refs={'initial': init})

        post_click_cmds = events[after_click_index:]
        self.assertFalse(
            any(cmd[0] == 'xdotool' for cmd in post_click_cmds),
            f'Observed xdotool calls after Fill 10 lines click before status check: {post_click_cmds}',
        )

    def test_manifest_and_scripts_invariants(self):
        manifest = json.loads((REPO / 'features/text-area-grow/feature.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['commit'], PIN)
        self.assertEqual(manifest['tour'], 'TEXT_AREA_TOUR')
        self.assertEqual(manifest['lifecycle'], 'text_area_tour')
        self.assertEqual(manifest['lifecycle_trace_targets'], ['yard_ui::text_area'])
        self.assertEqual(manifest['issues'], {'linux': 0, 'windows': 0})
        self.assertTrue(manifest['check_trace_errors'])
        expected = ['grow-type', 'grow-limit', 'grow-send', 'grow-width', 'grow-notes', 'text-area-grow-drag-keeps-parent']
        self.assertEqual(manifest['cases']['linux'], expected)
        self.assertEqual(manifest['cases']['windows'], expected)

        # Ensure pure ASCII Windows PowerShell script (never fails BOM check).
        ps_bytes = (REPO / 'features/text-area-grow/windows.ps1').read_bytes()
        self.assertTrue(all(b < 128 for b in ps_bytes), 'windows.ps1 must stay pure ASCII')


if __name__ == '__main__':
    unittest.main()
