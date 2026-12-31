"""Native AT-SPI/UIA accessibility tree, screenshot/OCR, and lifecycle trace checks for #84 text-area-grow."""

import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from logs import checked_running_lines

TEXT_AREAS = ('text', 'entry', 'ControlType.Edit')
BUTTONS = ('push button', 'ControlType.Button')
STATUSES = ('status bar', 'ControlType.StatusBar')
WINDOWS = ('frame', 'window', 'ControlType.Window')

MESSAGE_NAME = 'Message'
NOTES_NAME = 'Notes (no limit)'
SEND_NAME = 'Send'
FILL_NAME = 'Fill 10 lines'
NARROW_NAME = 'Narrow'
WIDE_NAME = 'Wide'

GROW_TYPE_LINES = (
    'Quokka line one',
    'Bramble line two',
    'Thistle line three',
)
GROW_LIMIT_SIX_LINES = tuple(f'Sixcap {i}' for i in range(1, 7))
FILL_10_LINES = tuple(f'Line {i}' for i in range(1, 11))
GROW_LIMIT_TAIL_APPEND = ' tailmark'
GROW_LIMIT_EXTRA_LINE = 'Endcap 11'
GROW_SEND_BUTTON_LINES = (
    'Saffron one',
    'Saffron two',
    'Saffron three',
)
GROW_SEND_CONFIRM_LINES = (
    'Cobalt alpha',
    'Cobalt beta',
    'Cobalt gamma',
)
GROW_WIDTH_LONG_LINE = (
    'Quarzite wrap line alpha bravo charlie delta echo foxtrot golf hotel '
    'india juliet kilo lima mike november oscar papa quebec romeo sierra tango zebra'
)
NOTES_LINE_PREFIX = 'Pebble'
NOTES_LAST_PREFIX = 'CairnEnd'
DRAG_CASE = 'text-area-grow-drag-keeps-parent'
DRAG_LINES = ('Alder one', 'Birch two', 'Cedar three', 'Elm four')

PRIVACY_SENTINELS = {
    DRAG_CASE: DRAG_LINES,
    'type': (
        'Quokka',
        'Bramble',
        'Thistle',
        'Quokka line one',
        'Bramble line two',
        'Thistle line three',
    ),
    'limit': (
        'Sixcap',
        'tailmark',
        'Endcap',
        'Line 10',
    ),
    'send': (
        'Saffron',
        'Cobalt',
    ),
    'width': (
        'Quarzite',
        'foxtrot',
        'november',
        'quebec',
    ),
    'notes': (
        'Pebble',
        'CairnEnd',
    ),
}

OCR_TIMEOUT_EXIT = 75


def valid_bounds(node):
    b = node.get('bounds') if isinstance(node, dict) else node
    if isinstance(b, (list, tuple)) and len(b) == 4 and b[2] > 0 and b[3] > 0:
        return [int(b[0]), int(b[1]), int(b[2]), int(b[3])]
    return None


def is_windows_tree(rows):
    return any(str(r.get('role') or '').startswith('ControlType.') for r in rows)


def status_text(row):
    return row.get('name') or row.get('text') or ''


def field_value(row):
    if 'value' in row and row['value'] is not None:
        return str(row['value'])
    return str(row.get('text') or '')


def parse_rows_status(text):
    match = re.fullmatch(r'Rows:\s*(\d+)(,\s*scrolling)?', text)
    assert match, f'Expected status line "Rows: N" or "Rows: N, scrolling", saw {text!r}'
    return int(match.group(1)), bool(match.group(2))


def find_unique(rows, name, roles, label=None):
    matches = [r for r in rows if r.get('name') == name and r.get('role') in roles]
    assert len(matches) == 1, (
        f'Expected one {label or roles} named {name!r}, saw {len(matches)}: '
        f'{[(r.get("role"), r.get("name"), r.get("bounds")) for r in matches]}'
    )
    return matches[0]


def find_message(rows):
    node = find_unique(rows, MESSAGE_NAME, TEXT_AREAS, 'text area')
    assert valid_bounds(node), f'Message text area has no valid bounds: {node}'
    return node


def find_notes(rows):
    node = find_unique(rows, NOTES_NAME, TEXT_AREAS, 'text area')
    assert valid_bounds(node), f'Notes text area has no valid bounds: {node}'
    return node


def find_button(rows, name):
    node = find_unique(rows, name, BUTTONS, 'button')
    assert valid_bounds(node), f'Button {name!r} has no valid bounds: {node}'
    return node


def find_status(rows):
    matches = [
        r for r in rows
        if r.get('role') in STATUSES and status_text(r).startswith('Rows:')
    ]
    assert len(matches) == 1, (
        f'Expected one Rows status bar, saw {[status_text(r) for r in matches]}'
    )
    return matches[0]


def find_window_bounds(rows):
    for r in rows:
        cb = valid_bounds(r.get('client_bounds'))
        if cb:
            return cb
    candidates = [
        valid_bounds(r)
        for r in rows
        if r.get('role') in WINDOWS and valid_bounds(r)
    ]
    assert candidates, 'Expected window bounds in accessibility snapshot'
    return max(candidates, key=lambda b: b[2] * b[3])


def check_text_area_a11y(node, windows):
    name = node.get('name')
    val = field_value(node)
    if windows:
        assert node.get('has_value_pattern') is True, (
            f'Expected Windows UIA ValuePattern on {name!r}: {node}'
        )
        assert node.get('has_text_pattern') is True, (
            f'Expected Windows UIA TextPattern on {name!r}: {node}'
        )
        doc = node.get('document_text')
        assert doc is not None, f'Expected UIA TextPattern document_text on {name!r}: {node}'
        assert doc == val, (
            f'UIA TextPattern document_text mismatch on {name!r}: '
            f'value={val!r}, document_text={doc!r}'
        )
    else:
        assert node.get('has_text_iface') is True, (
            f'Expected Linux AT-SPI Text interface on {name!r}: {node}'
        )
    return val


def core_nodes(rows):
    windows = is_windows_tree(rows)
    msg = find_message(rows)
    notes = find_notes(rows)
    send = find_button(rows, SEND_NAME)
    fill = find_button(rows, FILL_NAME)
    narrow = find_button(rows, NARROW_NAME)
    wide = find_button(rows, WIDE_NAME)
    status = find_status(rows)
    msg_val = check_text_area_a11y(msg, windows)
    notes_val = check_text_area_a11y(notes, windows)
    return {
        'windows': windows,
        'message': msg,
        'message_bounds': valid_bounds(msg),
        'message_value': msg_val,
        'notes': notes,
        'notes_bounds': valid_bounds(notes),
        'notes_value': notes_val,
        'send': send,
        'send_bounds': valid_bounds(send),
        'fill': fill,
        'narrow': narrow,
        'wide': wide,
        'status': status,
        'status_text': status_text(status),
    }


def approx(a, b, tol=2):
    return abs(int(a) - int(b)) <= tol


def notes_plan_from_initial(initial_rows):
    info = check_tree(initial_rows, 'initial')
    win = find_window_bounds(initial_rows)
    mx, my, mw, mh = info['message_bounds']
    nx, ny, nw, nh = info['notes_bounds']
    _ = (mx, my, mw, nx, nw)
    line_h = max(16, nh - mh)
    win_bottom = win[1] + win[3]
    remaining = max(0, win_bottom - (ny + nh))
    total_lines = max(20, 2 + (remaining // line_h) + 8)
    lines = [f'{NOTES_LINE_PREFIX} {i:02d}' for i in range(1, total_lines)]
    last_line = f'{NOTES_LAST_PREFIX} {total_lines:02d}'
    lines.append(last_line)
    return {
        'total_lines': total_lines,
        'line_h': line_h,
        'lines': lines,
        'last_line': last_line,
        'win_bounds': win,
    }


def card_heading(rows):
    # The tab has the same name. The card title is the lowest heading above Message.
    top = valid_bounds(find_message(rows))[1]
    headings = [valid_bounds(r) for r in rows if r.get('name') == 'Text area'
                and r.get('role') in ('heading', 'ControlType.Text', 'ControlType.Header')]
    positions = [b[:2] for b in headings if b and 0 <= b[1] < top]
    assert positions, 'Missing Text area card heading above Message'
    return max(positions, key=lambda p: p[1])


def check_tree(rows, phase, refs=None, plan=None):
    refs = refs or {}
    info = core_nodes(rows)
    mx, my, mw, mh = info['message_bounds']
    nx, ny, nw, nh = info['notes_bounds']
    sx, sy, sw, sh = info['send_bounds']
    _ = (mx, my, sx, sw, sh)
    st = info['status_text']
    msg_val = info['message_value']
    notes_val = info['notes_value']

    if phase in ('before-drag', 'after-drag'):
        assert notes_val == '\n'.join(DRAG_LINES), 'Expected four lines in unlimited Notes'
        assert info['notes']['focused'], 'Notes must have focus for the drag'
        heading = card_heading(rows)
        if phase == 'after-drag':
            before = refs['before-drag']
            assert heading == card_heading(before), 'Dragging inside Notes moved the card heading'
            assert info['notes_bounds'] == valid_bounds(find_notes(before)), 'Dragging moved Notes'
        return info

    if phase == 'initial':
        assert msg_val == '', f'Expected empty Message initially, got {msg_val!r}'
        assert notes_val == '', f'Expected empty Notes initially, got {notes_val!r}'
        assert st == 'Rows: 1', f'Expected initial status "Rows: 1", got {st!r}'
        assert my + mh <= sy + 2, (
            f'Message must sit above Send: message={info["message_bounds"]}, send={info["send_bounds"]}'
        )
        assert nh > mh, (
            f'Notes (min_rows=2) must start taller than Message (min_rows=1): notes_h={nh}, message_h={mh}'
        )
        return info

    if phase == 'message-focused':
        assert info['message'].get('focused') is True, (
            f'Expected Message focused, got focused={info["message"].get("focused")}'
        )
        return info

    if phase == 'notes-focused':
        assert info['notes'].get('focused') is True, (
            f'Expected Notes focused, got focused={info["notes"].get("focused")}'
        )
        return info

    if phase == 'type-line-1':
        init = core_nodes(refs['initial'])
        assert msg_val == GROW_TYPE_LINES[0], f'Expected line 1 value, got {msg_val!r}'
        assert st == 'Rows: 1', f'Expected status "Rows: 1" on line 1, got {st!r}'
        assert approx(mh, init['message_bounds'][3], 2), (
            f'Line 1 must stay 1 row tall: initial={init["message_bounds"][3]}, now={mh}'
        )
        return info

    if phase == 'type-line-2':
        init = core_nodes(refs['initial'])
        expected = '\n'.join(GROW_TYPE_LINES[:2])
        assert msg_val == expected, f'Expected 2 lines {expected!r}, got {msg_val!r}'
        assert st == 'Rows: 2', f'Expected status "Rows: 2", got {st!r}'
        step1 = mh - init['message_bounds'][3]
        assert step1 >= 12, f'Expected Message to grow by one row (>=12px): step1={step1}'
        send_shift = sy - init['send_bounds'][1]
        assert approx(send_shift, step1, 4), (
            f'Send button shift ({send_shift}) must track Message growth ({step1})'
        )
        return {**info, 'step1': step1}

    if phase == 'type-line-3':
        init = core_nodes(refs['initial'])
        line2 = core_nodes(refs['line-2'])
        expected = '\n'.join(GROW_TYPE_LINES)
        assert msg_val == expected, f'Expected 3 lines {expected!r}, got {msg_val!r}'
        assert st == 'Rows: 3', f'Expected status "Rows: 3", got {st!r}'
        h1 = init['message_bounds'][3]
        h2 = line2['message_bounds'][3]
        step1 = h2 - h1
        step2 = mh - h2
        assert step1 >= 12 and step2 >= 12, (
            f'Expected positive row growth per line: h1={h1}, h2={h2}, h3={mh}'
        )
        assert approx(step2, step1, 4), (
            f'Expected uniform one-row growth per line: step1={step1}, step2={step2}'
        )
        send_shift_total = sy - init['send_bounds'][1]
        assert approx(send_shift_total, mh - h1, 4), (
            f'Send total shift ({send_shift_total}) must track 2-row growth ({mh - h1})'
        )
        return {**info, 'step1': step1, 'step2': step2}

    if phase == 'limit-filled':
        init = core_nodes(refs['initial'])
        expected = '\n'.join(FILL_10_LINES)
        assert msg_val == expected, f'Expected 10 filled lines, got {msg_val!r}'
        assert st == 'Rows: 6, scrolling', f'Expected "Rows: 6, scrolling", got {st!r}'
        h1 = init['message_bounds'][3]
        assert mh >= h1 + 5 * 12, (
            f'Expected Fill 10 lines to grow Message to 6 rows: h1={h1}, h_fill={mh}'
        )
        return info

    if phase == 'limit-typed-end':
        filled = core_nodes(refs['filled'])
        expected = '\n'.join(FILL_10_LINES) + GROW_LIMIT_TAIL_APPEND + '\n' + GROW_LIMIT_EXTRA_LINE
        assert msg_val == expected, f'Expected 11 lines after typing at end, got {msg_val!r}'
        assert st == 'Rows: 6, scrolling', f'Expected "Rows: 6, scrolling", got {st!r}'
        assert approx(mh, filled['message_bounds'][3], 2), (
            f'Typing at the end past 6 rows must not change height: '
            f'filled={filled["message_bounds"][3]}, now={mh}'
        )
        assert approx(sy, filled['send_bounds'][1], 2), (
            f'Send y must not move when typing past 6 rows: '
            f'filled={filled["send_bounds"][1]}, now={sy}'
        )
        return info

    if phase == 'limit-cleared':
        init = core_nodes(refs['initial'])
        assert msg_val == '', f'Expected empty Message after Send, got {msg_val!r}'
        assert st == 'Rows: 1', f'Expected "Rows: 1" after Send, got {st!r}'
        assert approx(mh, init['message_bounds'][3], 2), (
            f'Send must restore 1-row height: initial={init["message_bounds"][3]}, now={mh}'
        )
        return info

    if phase == 'limit-six':
        init = core_nodes(refs['initial'])
        filled = core_nodes(refs['filled'])
        expected = '\n'.join(GROW_LIMIT_SIX_LINES)
        assert msg_val == expected, f'Expected 6 typed lines, got {msg_val!r}'
        assert st == 'Rows: 6', f'Expected "Rows: 6" (not scrolling) for 6 lines, got {st!r}'
        h1 = init['message_bounds'][3]
        assert mh >= h1 + 5 * 12, f'Expected 6 rows height: h1={h1}, h6={mh}'
        h_fill = filled['message_bounds'][3]
        assert approx(mh, h_fill, 2), (
            f'Fill 10 lines height ({h_fill}) must match 6 typed lines height ({mh})'
        )
        assert approx(sy, filled['send_bounds'][1], 2), (
            f'Fill 10 lines Send y ({filled["send_bounds"][1]}) must match 6 typed lines ({sy})'
        )
        return info

    if phase == 'send-before-button':
        init = core_nodes(refs['initial'])
        expected = '\n'.join(GROW_SEND_BUTTON_LINES)
        assert msg_val == expected, f'Expected 3 lines before Send, got {msg_val!r}'
        assert st == 'Rows: 3', f'Expected "Rows: 3" before Send, got {st!r}'
        assert mh >= init['message_bounds'][3] + 2 * 12, (
            f'Message must grow before Send: initial={init["message_bounds"][3]}, now={mh}'
        )
        return info

    if phase == 'send-after-button':
        init = core_nodes(refs['initial'])
        assert msg_val == '', f'Expected empty Message after Send button, got {msg_val!r}'
        assert st == 'Rows: 1', f'Expected "Rows: 1" after Send button, got {st!r}'
        assert approx(mh, init['message_bounds'][3], 2), (
            f'Send button must return Message to 1 row: initial={init["message_bounds"][3]}, now={mh}'
        )
        assert approx(sy, init['send_bounds'][1], 4), (
            f'Send button y must return after Send: initial={init["send_bounds"][1]}, now={sy}'
        )
        return info

    if phase == 'send-before-confirm':
        init = core_nodes(refs['initial'])
        expected = '\n'.join(GROW_SEND_CONFIRM_LINES)
        assert msg_val == expected, f'Expected 3 lines before confirm key, got {msg_val!r}'
        assert st == 'Rows: 3', f'Expected "Rows: 3" before confirm key, got {st!r}'
        assert mh >= init['message_bounds'][3] + 2 * 12, (
            f'Message must grow before confirm key: initial={init["message_bounds"][3]}, now={mh}'
        )
        return info

    if phase == 'send-after-confirm':
        init = core_nodes(refs['initial'])
        assert msg_val == '', f'Expected empty Message after confirm key, got {msg_val!r}'
        assert st == 'Rows: 1', f'Expected "Rows: 1" after confirm key, got {st!r}'
        assert approx(mh, init['message_bounds'][3], 2), (
            f'Confirm key must return Message to 1 row: initial={init["message_bounds"][3]}, now={mh}'
        )
        assert approx(sy, init['send_bounds'][1], 4), (
            f'Send button y must return after confirm key: initial={init["send_bounds"][1]}, now={sy}'
        )
        return info

    if phase == 'width-wide-before':
        init = core_nodes(refs['initial'])
        assert msg_val == GROW_WIDTH_LONG_LINE, (
            f'Expected long line in Message, got len={len(msg_val)} {msg_val[:60]!r}'
        )
        wide_rows, scrolling = parse_rows_status(st)
        assert 2 <= wide_rows <= 5 and not scrolling, (
            f'Expected long line to wrap to 2..5 non-scrolling rows when wide, got {st!r}'
        )
        assert approx(mw, init['message_bounds'][2], 4), (
            f'Wide width changed unexpectedly: init={init["message_bounds"][2]}, now={mw}'
        )
        assert mh >= init['message_bounds'][3] + 12, (
            f'Expected wrapped long line taller than 1 row: init={init["message_bounds"][3]}, now={mh}'
        )
        return {**info, 'rows': wide_rows, 'scrolling': scrolling}

    if phase == 'width-narrow':
        wide = core_nodes(refs['wide-before'])
        wide_rows, _ = parse_rows_status(wide['status_text'])
        assert msg_val == GROW_WIDTH_LONG_LINE, (
            f'Long line value changed on Narrow: len={len(msg_val)}'
        )
        assert mw < wide['message_bounds'][2] - 60, (
            f'Narrow must shrink Message width substantially: wide={wide["message_bounds"][2]}, narrow={mw}'
        )
        narrow_rows, narrow_scrolling = parse_rows_status(st)
        assert narrow_rows > wide_rows, (
            f'Narrow must wrap into more rows than Wide: wide={wide_rows}, narrow={st!r}'
        )
        assert mh >= wide['message_bounds'][3] + 12, (
            f'Narrow must grow Message height: wide={wide["message_bounds"][3]}, narrow={mh}'
        )
        assert sy >= wide['send_bounds'][1] + 12, (
            f'Narrow must push Send button down: wide={wide["send_bounds"][1]}, narrow={sy}'
        )
        return {**info, 'rows': narrow_rows, 'scrolling': narrow_scrolling}

    if phase == 'width-wide-after':
        wide = core_nodes(refs['wide-before'])
        assert msg_val == GROW_WIDTH_LONG_LINE, (
            f'Long line value changed on Wide: len={len(msg_val)}'
        )
        assert st == wide['status_text'], (
            f'Wide must restore status {wide["status_text"]!r}, got {st!r}'
        )
        assert approx(mw, wide['message_bounds'][2], 4), (
            f'Wide must restore Message width: before={wide["message_bounds"][2]}, after={mw}'
        )
        assert approx(mh, wide['message_bounds'][3], 2), (
            f'Wide must shrink Message back to wide height: before={wide["message_bounds"][3]}, after={mh}'
        )
        assert approx(sy, wide['send_bounds'][1], 4), (
            f'Wide must restore Send y: before={wide["send_bounds"][1]}, after={sy}'
        )
        return info

    if phase == 'notes-grown':
        assert plan is not None, 'notes-grown requires notes plan'
        init = core_nodes(refs['initial'])
        win = find_window_bounds(rows)
        win_y, win_h = win[1], win[3]
        win_bottom = win_y + win_h
        expected = '\n'.join(plan['lines'])
        assert notes_val == expected, (
            f'Expected Notes to hold all {plan["total_lines"]} lines; '
            f'got {len(notes_val.splitlines())} lines (tail={notes_val[-60:]!r})'
        )
        line_h = int(plan['line_h'])
        total_lines = int(plan['total_lines'])
        init_ny = init['notes_bounds'][1]
        init_nh = init['notes_bounds'][3]
        min_grown_h = init_nh + int((total_lines - 2) * line_h * 0.8)
        assert nh >= min_grown_h and nh > 10 * line_h, (
            f'Notes (no limit) must keep growing for all {total_lines} lines: '
            f'init_h={init_nh}, grown_h={nh}, min_expected={min_grown_h}, line_h={line_h}'
        )
        assert init_ny + nh > win_bottom + 4 * line_h, (
            f'Notes must grow past window bottom: init_ny={init_ny}, nh={nh}, win_bottom={win_bottom}'
        )
        assert ny < init_ny - 20, (
            f'CardScroll must scroll down as Notes grows past window bottom: '
            f'init_ny={init_ny}, grown_ny={ny}'
        )
        assert my < init['message_bounds'][1] - 20, (
            f'Message must scroll up with the card: init_my={init["message_bounds"][1]}, grown_my={my}'
        )
        caret_bottom = ny + nh
        caret_top = caret_bottom - line_h
        assert caret_top >= win_y + 24, (
            f'Caret line top ({caret_top}) must stay below window top ({win_y})'
        )
        assert caret_bottom <= win_bottom + 6, (
            f'Caret line bottom ({caret_bottom}) must stay inside window bottom ({win_bottom})'
        )
        vis_top = max(ny + 8, win_y + 92)
        vis_bottom = min(caret_bottom - 8, win_bottom - 20)
        assert vis_bottom - vis_top >= 24, (
            f'Visible Notes target region too small for wheel: [{vis_top}..{vis_bottom}]'
        )
        wheel_x = nx + nw // 2
        wheel_y = (vis_top + vis_bottom) // 2
        crop_top = max(win_y, caret_bottom - max(96, 4 * line_h))
        crop_h = max(line_h, min(win_bottom, caret_bottom + 6) - crop_top)
        return {
            **info,
            'wheel_x': wheel_x,
            'wheel_y': wheel_y,
            'caret_crop': [nx, crop_top, nw, crop_h],
        }

    if phase == 'notes-scrolled':
        grown = core_nodes(refs['notes-grown'])
        assert notes_val == grown['notes_value'], 'Wheel scrolling must not alter Notes text'
        assert approx(nh, grown['notes_bounds'][3], 2), (
            f'Wheel scrolling must not resize Notes: grown_h={grown["notes_bounds"][3]}, now_h={nh}'
        )
        assert ny > grown['notes_bounds'][1] + 30, (
            f'Wheel up over Notes must scroll the card up (increase Notes y): '
            f'before={grown["notes_bounds"][1]}, after={ny}'
        )
        assert my > grown['message_bounds'][1] + 30, (
            f'Wheel up over Notes must scroll the whole card (increase Message y): '
            f'before={grown["message_bounds"][1]}, after={my}'
        )
        return info

    raise AssertionError(f'Unknown text-area-grow phase {phase!r}')


# --- Pure-Python PNG crop, OCR, and pixel diff ---

def read_png(path):
    data = Path(path).read_bytes()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise SystemExit(f'{path}: not a PNG image')
    pos = 8
    width = height = bit_depth = color_type = None
    plte = None
    idat = bytearray()
    while pos < len(data):
        length = struct.unpack('>I', data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b'IHDR':
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack('>IIBBBBB', chunk)
            if interlace != 0:
                raise SystemExit(f'{path}: unsupported PNG interlace={interlace}')
            if color_type == 3:
                if bit_depth not in (1, 2, 4, 8):
                    raise SystemExit(f'{path}: unsupported indexed PNG bit_depth={bit_depth}')
            elif bit_depth != 8:
                raise SystemExit(f'{path}: unsupported PNG bit_depth={bit_depth}')
        elif kind == b'PLTE':
            plte = [chunk[i:i + 3] for i in range(0, len(chunk), 3)]
        elif kind == b'IDAT':
            idat.extend(chunk)
        elif kind == b'IEND':
            break
    samples_per_pixel = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if samples_per_pixel is None:
        raise SystemExit(f'{path}: unsupported PNG color_type={color_type}')
    if color_type == 3 and not plte:
        raise SystemExit(f'{path}: indexed PNG missing PLTE chunk')
    raw = zlib.decompress(bytes(idat))
    stride = (width * samples_per_pixel * bit_depth + 7) // 8
    bpp = max(1, (samples_per_pixel * bit_depth + 7) // 8)
    rows = []
    prev = bytearray(stride)
    idx = 0
    for _ in range(height):
        filt = raw[idx]
        idx += 1
        row = bytearray(raw[idx:idx + stride])
        idx += stride
        if filt == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        elif filt != 0:
            raise SystemExit(f'{path}: unsupported PNG filter {filt}')
        prev = row
        if color_type == 3:
            rgb = bytearray(width * 3)
            mask = (1 << bit_depth) - 1
            ppb = 8 // bit_depth
            for x in range(width):
                ci = (row[x // ppb] >> (8 - bit_depth * (1 + (x % ppb)))) & mask
                rgb[x * 3:x * 3 + 3] = plte[ci]
            rows.append(rgb)
        else:
            rows.append(row)
    out_channels = 3 if color_type == 3 else samples_per_pixel
    return width, height, out_channels, rows


def write_png(path, width, height, rgb_rows):
    def chunk(kind, payload):
        return (
            struct.pack('>I', len(payload))
            + kind
            + payload
            + struct.pack('>I', zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    raw = b''.join(b'\0' + bytes(row) for row in rgb_rows)
    Path(path).write_bytes(
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', header)
        + chunk(b'IDAT', zlib.compress(raw))
        + chunk(b'IEND', b'')
    )


def crop_for_ocr(png_path, out_path, box, *, origin=(0, 0), scale=2, padding=16, inset=0):
    w, h, ch, rows = read_png(png_path)
    bx, by, bw, bh = [int(v) for v in box]
    ox, oy = int(origin[0]), int(origin[1])
    x0 = max(0, min(w - 1, bx - ox + inset))
    y0 = max(0, min(h - 1, by - oy + inset))
    x1 = max(x0 + 1, min(w, bx - ox + bw - inset))
    y1 = max(y0 + 1, min(h, by - oy + bh - inset))
    crop_w = x1 - x0
    crop_h = y1 - y0
    assert crop_w > 0 and crop_h > 0, (
        f'Empty crop box {box} relative to origin {origin} on {w}x{h} image'
    )
    pixels = []
    for y in range(y0, y1):
        src = rows[y]
        out_row = []
        for x in range(x0, x1):
            o = x * ch
            if ch >= 3:
                rgb = (src[o], src[o + 1], src[o + 2])
            else:
                rgb = (src[o], src[o], src[o])
            out_row.append(rgb)
        pixels.append(out_row)

    edges = pixels[0] + pixels[-1] + [r[0] for r in pixels] + [r[-1] for r in pixels]
    rs = sorted(p[0] for p in edges)
    gs = sorted(p[1] for p in edges)
    bs = sorted(p[2] for p in edges)
    mid = len(edges) // 2
    bg = (rs[mid], gs[mid], bs[mid])
    lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
    invert = lum < 128.0
    if invert:
        bg = (255 - bg[0], 255 - bg[1], 255 - bg[2])
        pixels = [[(255 - p[0], 255 - p[1], 255 - p[2]) for p in row] for row in pixels]

    full_w = crop_w + 2 * padding
    full_h = crop_h + 2 * padding
    border_row = bytes(bg) * (full_w * scale)
    scaled_rows = [border_row] * (padding * scale)
    for row in pixels:
        padded = [bg] * padding + row + [bg] * padding
        line = b''.join(bytes(p) * scale for p in padded)
        scaled_rows.extend([line] * scale)
    scaled_rows.extend([border_row] * (padding * scale))
    write_png(out_path, full_w * scale, full_h * scale, scaled_rows)
    return full_w * scale, full_h * scale


def run_ocr(command):
    for attempt in range(2):
        try:
            return subprocess.check_output(
                command,
                encoding='utf-8',
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            if attempt == 1:
                print('OCR timed out after two 30-second attempts (runner infrastructure).', file=sys.stderr)
                raise SystemExit(OCR_TIMEOUT_EXIT)


def check_ocr(engine, png_path, present=(), absent=(), *, timeout=None):
    image = Path(png_path)
    command = [engine, str(image), 'stdout', '--psm', '6']
    output = (run_ocr(command) if timeout is None else subprocess.check_output(
        command, encoding='utf-8', stderr=subprocess.DEVNULL, timeout=timeout,
    ))
    image.with_suffix('.txt').write_text(output, encoding='utf-8')
    normalized = ' '.join(output.split())
    missing = [pat for pat in present if not re.search(pat, normalized, re.IGNORECASE)]
    unwanted = [pat for pat in absent if re.search(pat, normalized, re.IGNORECASE)]
    if missing or unwanted:
        raise AssertionError(
            f'{image.name} OCR mismatch: missing={missing}, unwanted={unwanted}; observed={normalized!r}'
        )
    return normalized


def diff_images(a_path, b_path, min_changed=500, region=None, origin=(0, 0)):
    wa, ha, ca, ra = read_png(a_path)
    wb, hb, cb, rb = read_png(b_path)
    w, h = min(wa, wb), min(ha, hb)
    if region is not None:
        rx, ry, rw, rh = [int(v) for v in region]
        ox, oy = int(origin[0]), int(origin[1])
        x0 = max(0, min(w - 1, rx - ox))
        y0 = max(0, min(h - 1, ry - oy))
        x1 = max(x0 + 1, min(w, rx - ox + rw))
        y1 = max(y0 + 1, min(h, ry - oy + rh))
    else:
        x0, y0, x1, y1 = 0, 0, w, h
    changed = 0
    for y in range(y0, y1):
        row_a, row_b = ra[y], rb[y]
        for x in range(x0, x1):
            oa, ob = x * ca, x * cb
            da = (row_a[oa], row_a[oa + 1], row_a[oa + 2]) if ca >= 3 else (row_a[oa],) * 3
            db = (row_b[ob], row_b[ob + 1], row_b[ob + 2]) if cb >= 3 else (row_b[ob],) * 3
            if max(abs(u - v) for u, v in zip(da, db)) > 12:
                changed += 1
    assert changed >= min_changed, (
        f'Expected >= {min_changed} changed pixels between {Path(a_path).name} and '
        f'{Path(b_path).name}, found {changed}.'
    )
    return changed


# --- Lifecycle trace & privacy verification ---

def load_trace(directory):
    _scripts = str(Path(__file__).resolve().parents[2] / 'scripts')
    if _scripts not in sys.path:
        sys.path.insert(0, _scripts)
    from logs import iter_lifecycle_lines, lifecycle_paths
    logs = Path(directory) / 'home/logs'
    assert lifecycle_paths(logs), f'Missing lifecycle trace at {logs / "lifecycle.jsonl"}'
    rows = []
    for raw in iter_lifecycle_lines(logs):
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def scan_privacy(directory, sentinels):
    directory = Path(directory)
    candidates = [
        directory / 'home/logs/yard.log.old',
        directory / 'home/logs/yard.log',
        directory / 'home/logs/lifecycle.old.jsonl',
        directory / 'home/logs/lifecycle.jsonl',
        directory / 'stdout.log',
        directory / 'stderr.log',
    ]
    leaks = []
    for path in candidates:
        if not path.is_file():
            continue
        text = path.read_text(encoding='utf-8-sig', errors='replace')
        lower = text.casefold()
        for sentinel in sentinels:
            if sentinel.casefold() in lower:
                leaks.append(f'{path.name} leaked {sentinel!r}')
    assert not leaks, 'Privacy check failed: ' + '; '.join(leaks)


def extract_height_records(rows):
    """Return list of (index, rows_int) for every text-area-height trace record, validating schema."""
    records = []
    for idx, r in enumerate(rows):
        is_height_span = r.get('kind') == 'group-start' and r.get('name') == 'text-area-height'
        is_height_line = r.get('kind') == 'line' and r.get('message') == 'text-area-height'
        if not (is_height_span or is_height_line):
            continue
        assert is_height_line, f'Expected text-area-height as a TRACE line event, saw {r}'
        assert r.get('level') == 'TRACE', f'text-area-height must log at TRACE level, saw {r}'
        assert r.get('target') == 'yard_ui::text_area', (
            f'Unexpected text-area-height target {r.get("target")!r}: {r}'
        )
        fields = r.get('fields') or {}
        assert set(fields.keys()) == {'rows'}, (
            f'text-area-height must carry only {{rows}}, saw {fields}'
        )
        val = fields['rows']
        assert isinstance(val, int) and not isinstance(val, bool) and val >= 1, (
            f'text-area-height rows must be a positive int, saw {val!r}'
        )
        records.append((idx, val))
    return records


def load_optional_snapshot(directory, stem):
    directory = Path(directory)
    for suffix in ('-atspi.json', '-uia.json'):
        path = directory / f'{stem}{suffix}'
        if path.is_file():
            return json.loads(path.read_text(encoding='utf-8-sig'))
    return None


def trace_check(directory, case_slug, os_name=None):
    directory = Path(directory)
    home = directory / 'home'
    resolved_os = os_name or ('windows' if os.name == 'nt' else 'linux')
    os.environ.setdefault('RESULTS', str(directory.resolve().parent))
    from results import diagnostic_check

    # Drag checks lifecycle WARN/ERROR only in app-running below. Keep the
    # shared yard.log error and restart checks for every case.
    detail, failed, _, restarts, _ = diagnostic_check(
        directory.name,
        resolved_os,
        None,
        (),
        check_trace_errors=case_slug != DRAG_CASE,
        home=home,
        check_warnings=case_slug != DRAG_CASE,
    )
    assert not failed and not restarts, detail

    assert case_slug in PRIVACY_SENTINELS, f'Unknown text-area-grow case slug {case_slug!r}'
    scan_privacy(directory, PRIVACY_SENTINELS[case_slug])

    rows = load_trace(directory)
    groups = [(idx, r) for idx, r in enumerate(rows) if r.get('kind') == 'group-start']
    heights = extract_height_records(rows)

    def matching_groups(name, **fields):
        return [
            (idx, g) for idx, g in groups
            if g.get('name') == name
            and all(g.get('fields', {}).get(k) == v for k, v in fields.items())
        ]

    assert matching_groups('text-area-tour-init'), 'Expected text-area-tour-init group'

    if case_slug == DRAG_CASE:
        lines = checked_running_lines(rows)
        assert any(r.get('message') == 'text-area-height' and r['fields']['rows'] == 4
                   for r in lines), 'Missing trace of Notes growing to four rows'
        assert not any(r.get('kind') == 'line' and r.get('message') == 'text area drag scroll'
                       for r in rows), 'Unexpected drag scrolling inside unlimited Notes'
        before = load_optional_snapshot(directory, 'before-drag')
        after = load_optional_snapshot(directory, 'after-drag')
        assert before and after, 'Missing drag snapshots'
        check_tree(before, 'before-drag')
        check_tree(after, 'after-drag', refs={'before-drag': before})
        copied = int((directory / 'drag-length.txt').read_text())
        assert len('\n'.join(DRAG_LINES[1:3])) <= copied <= len('\n'.join(DRAG_LINES)), (
            f'Drag must select across lines, copied {copied} bytes')
        return

    if case_slug == 'type':
        edits = matching_groups('text-area-edit')
        types = matching_groups('text-area-edit', kind='type')
        newlines = matching_groups('text-area-edit', kind='newline')
        assert types, 'Expected text-area-edit{kind=type} in grow-type'
        assert len(newlines) >= 2, f'Expected >= 2 newline edits in grow-type, saw {len(newlines)}'
        first_edit_idx = edits[0][0]
        after_edit = [v for idx, v in heights if idx > first_edit_idx]
        assert after_edit == [2, 3], (
            f'Expected text-area-height rows [2, 3] after typing 3 lines, saw {after_edit} '
            f'(all height records: {heights})'
        )
        return

    if case_slug == 'limit':
        fills = matching_groups('text-area-tour-fill')
        sends = matching_groups('text-area-tour-send')
        assert len(fills) == 1, f'Expected one text-area-tour-fill group, saw {len(fills)}'
        assert len(sends) == 1, f'Expected one text-area-tour-send group, saw {len(sends)}'
        fill_idx = fills[0][0]
        send_idx = sends[0][0]
        assert fill_idx < send_idx, 'Expected Fill 10 lines before Send reset in grow-limit'
        edits_between = [
            (idx, g) for idx, g in matching_groups('text-area-edit')
            if fill_idx < idx < send_idx
        ]
        assert edits_between, 'Expected keyboard edits at the end after Fill 10 lines'
        heights_between = [v for idx, v in heights if fill_idx < idx < send_idx]
        assert heights_between == [6], (
            f'Expected only text-area-height{{rows=6}} after Fill 10 lines and none while typing at end, '
            f'saw {heights_between}'
        )
        heights_after_send = [v for idx, v in heights if idx > send_idx]
        assert heights_after_send and heights_after_send[0] == 1 and heights_after_send[-1] == 6, (
            f'Expected height to reset to 1 and grow to 6 after typing 6 lines, saw {heights_after_send}'
        )
        assert all(v <= 6 for _, v in heights), (
            f'Bounded Message must never emit text-area-height > 6 in grow-limit: {heights}'
        )
        return

    if case_slug == 'send':
        sends = matching_groups('text-area-tour-send')
        confirms = matching_groups('text-area-confirm')
        assert len(sends) == 2, (
            f'Expected 2 text-area-tour-send groups (Send button + confirm key), saw {len(sends)}'
        )
        assert len(confirms) == 1, (
            f'Expected 1 text-area-confirm group (confirm key), saw {len(confirms)}'
        )
        send1_idx, send2_idx = sends[0][0], sends[1][0]
        edits_between = [
            idx for idx, _ in matching_groups('text-area-edit')
            if send1_idx < idx < send2_idx
        ]
        assert edits_between, 'Expected typing between Send button and confirm key'
        next_edit_idx = edits_between[0]
        after_send1 = [v for idx, v in heights if send1_idx < idx < next_edit_idx]
        assert 1 in after_send1, (
            f'Expected text-area-height{{rows=1}} after Send button, saw {after_send1}'
        )
        after_send2 = [v for idx, v in heights if idx > send2_idx]
        assert 1 in after_send2, (
            f'Expected text-area-height{{rows=1}} after confirm key, saw {after_send2}'
        )
        return

    if case_slug == 'width':
        widths = matching_groups('text-area-tour-width')
        flags = [g.get('fields', {}).get('narrow') for _, g in widths]
        assert flags == [True, False], (
            f'Expected text-area-tour-width narrow=[True, False], saw {flags}'
        )
        narrow_idx, wide_idx = widths[0][0], widths[1][0]
        edits_before = [idx for idx, _ in matching_groups('text-area-edit') if idx < narrow_idx]
        assert edits_before, 'Expected long line typing before Narrow'
        first_edit_idx = edits_before[0]
        before_narrow = [v for idx, v in heights if first_edit_idx < idx < narrow_idx]
        between = [v for idx, v in heights if narrow_idx < idx < wide_idx]
        after_wide = [v for idx, v in heights if idx > wide_idx]
        assert before_narrow, f'Expected text-area-height while typing long line: {heights}'
        assert between, f'Expected text-area-height on Narrow: {heights}'
        assert after_wide, f'Expected text-area-height on Wide: {heights}'
        wide_rows = before_narrow[-1]
        narrow_rows = between[-1]
        restored_rows = after_wide[-1]
        assert narrow_rows > wide_rows, (
            f'Expected Narrow height rows ({narrow_rows}) > Wide ({wide_rows})'
        )
        assert restored_rows == wide_rows, (
            f'Expected Wide height rows ({restored_rows}) to return to {wide_rows}'
        )
        wide_snap = load_optional_snapshot(directory, 'wide-before')
        narrow_snap = load_optional_snapshot(directory, 'narrow')
        if wide_snap is not None:
            obs_wide, _ = parse_rows_status(core_nodes(wide_snap)['status_text'])
            assert wide_rows == obs_wide, (
                f'Trace wide rows ({wide_rows}) disagreed with UI status ({obs_wide})'
            )
        if narrow_snap is not None:
            obs_narrow, _ = parse_rows_status(core_nodes(narrow_snap)['status_text'])
            assert narrow_rows == obs_narrow, (
                f'Trace narrow rows ({narrow_rows}) disagreed with UI status ({obs_narrow})'
            )
        return

    if case_slug == 'notes':
        edits = matching_groups('text-area-edit')
        newlines = matching_groups('text-area-edit', kind='newline')
        assert edits, 'Expected text-area-edit groups in grow-notes'
        plan_path = directory / 'notes-plan.json'
        expected_lines = None
        if plan_path.is_file():
            expected_lines = int(json.loads(plan_path.read_text(encoding='utf-8-sig'))['total_lines'])
        min_newlines = (expected_lines - 1) if expected_lines else 19
        assert len(newlines) >= min_newlines, (
            f'Expected >= {min_newlines} newline edits in grow-notes, saw {len(newlines)}'
        )
        first_edit_idx = edits[0][0]
        after_edit = [v for idx, v in heights if idx > first_edit_idx]
        assert after_edit, f'Expected growing text-area-height records in grow-notes, saw {heights}'
        assert all(a < b for a, b in zip(after_edit, after_edit[1:])), (
            f'Expected strictly increasing Notes height records, saw {after_edit}'
        )
        target_rows = expected_lines or 20
        assert after_edit[-1] >= target_rows, (
            f'Expected Notes text-area-height to reach >= {target_rows} rows (no limit), '
            f'saw {after_edit[-1]} ({after_edit})'
        )
        assert len(after_edit) >= 5, (
            f'Expected multiple growing text-area-height records in grow-notes, saw {after_edit}'
        )
        if expected_lines is not None:
            assert after_edit[-1] == expected_lines, (
                f'Expected final Notes text-area-height={expected_lines}, saw {after_edit[-1]}'
            )
        return

    raise AssertionError(f'Unknown text-area-grow case slug {case_slug!r}')


def parse_refs(args):
    refs = {}
    plan = None
    i = 0
    while i < len(args):
        if args[i] == '--ref':
            key, path = args[i + 1].split('=', 1)
            refs[key] = json.loads(Path(path).read_text(encoding='utf-8-sig'))
            i += 2
        elif args[i] == '--plan':
            plan = json.loads(Path(args[i + 1]).read_text(encoding='utf-8-sig'))
            i += 2
        else:
            raise SystemExit(f'Unexpected argument {args[i]!r}')
    return refs, plan


def parse_box(raw):
    parts = [int(p) for p in raw.split(',')]
    assert len(parts) == 4, f'Expected x,y,w,h box, got {raw!r}'
    return parts


def parse_origin(raw):
    parts = [int(p) for p in raw.split(',')]
    assert len(parts) == 2, f'Expected x,y origin, got {raw!r}'
    return (parts[0], parts[1])


def main():
    cmd = sys.argv[1]
    if cmd == 'tree':
        path = Path(sys.argv[2])
        phase = sys.argv[3]
        refs, plan = parse_refs(sys.argv[4:])
        rows = json.loads(path.read_text(encoding='utf-8-sig'))
        info = check_tree(rows, phase, refs=refs, plan=plan)
        summary = {
            'phase': phase,
            'status': info['status_text'],
            'message_bounds': info['message_bounds'],
            'notes_bounds': info['notes_bounds'],
            'send_bounds': info['send_bounds'],
        }
        for key in ('wheel_x', 'wheel_y', 'caret_crop', 'step1', 'step2', 'rows', 'scrolling'):
            if key in info:
                summary[key] = info[key]
        print(json.dumps(summary))
    elif cmd == 'notes-plan':
        rows = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
        plan = notes_plan_from_initial(rows)
        if len(sys.argv) > 3:
            Path(sys.argv[3]).write_text(json.dumps(plan, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(plan))
    elif cmd == 'crop-ocr':
        # crop-ocr <engine> <src_png> <crop_png> <x,y,w,h> <ox,oy> [--present pat]... [--absent pat]...
        engine = sys.argv[2]
        src_png, crop_png = sys.argv[3], sys.argv[4]
        box = parse_box(sys.argv[5])
        origin = parse_origin(sys.argv[6])
        present, absent = [], []
        i = 7
        while i < len(sys.argv):
            if sys.argv[i] == '--present':
                present.append(sys.argv[i + 1])
                i += 2
            elif sys.argv[i] == '--absent':
                absent.append(sys.argv[i + 1])
                i += 2
            else:
                raise SystemExit(f'Unexpected OCR arg {sys.argv[i]!r}')
        crop_for_ocr(src_png, crop_png, box, origin=origin)
        text = check_ocr(engine, crop_png, present=present, absent=absent)
        print(f'{Path(crop_png).name} OCR matched present={present} absent={absent}: {text[:160]!r}')
    elif cmd == 'diff-images':
        # diff-images <png_a> <png_b> <min_changed> [x,y,w,h ox,oy]
        a_path, b_path = sys.argv[2], sys.argv[3]
        min_changed = int(sys.argv[4])
        region = parse_box(sys.argv[5]) if len(sys.argv) > 5 else None
        origin = parse_origin(sys.argv[6]) if len(sys.argv) > 6 else (0, 0)
        changed = diff_images(a_path, b_path, min_changed=min_changed, region=region, origin=origin)
        print(f'Verified visual change between {Path(a_path).name} and {Path(b_path).name}: {changed} pixels changed.')
    elif cmd == 'trace':
        os_name = sys.argv[4] if len(sys.argv) > 4 else None
        trace_check(sys.argv[2], sys.argv[3], os_name=os_name)
        print(f'Verified text-area-grow trace for {sys.argv[3]}.')
    else:
        raise SystemExit(f'Unknown command {cmd!r}')


if __name__ == '__main__':
    main()
