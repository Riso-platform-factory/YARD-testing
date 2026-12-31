"""Native AT-SPI/UIA accessibility tree, screenshot/OCR, and lifecycle trace checks for #85 text-completion."""

import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))

TEXT_FIELDS = ('text', 'entry', 'ControlType.Edit')
BUTTONS = ('push button', 'ControlType.Button')
STATUSES = ('status bar', 'ControlType.StatusBar')
LISTBOXES = ('list box', 'list', 'ControlType.List')
OPTIONS = ('list item', 'ControlType.ListItem')
DIALOGS = ('dialog', 'ControlType.Window')
WINDOWS = ('frame', 'window', 'ControlType.Window')

MESSAGE_NAME = 'Message'
SEARCH_NAME = 'Search'
OPEN_DIALOG_NAME = 'In a dialog'
DIALOG_NAME = 'Mention a person'
PERSON_NAME = 'Person'

PEOPLE = (
    ('Ada', 'Mathematician'),
    ('Alan', 'Researcher'),
    ('Grace', 'Compiler pioneer'),
    ('Linus', 'Engineer'),
    ('Margaret', 'Software engineer'),
    ('Barbara', 'Computer scientist'),
    ('Ken', 'Systems programmer'),
)
PEOPLE_FILTER_A = (
    ('Ada', 'Mathematician'),
    ('Alan', 'Researcher'),
    ('Grace', 'Compiler pioneer'),
    ('Margaret', 'Software engineer'),
    ('Barbara', 'Computer scientist'),
)
THREADS = (
    ('release-notes', 'Thread'),
    ('login-bug', 'Thread'),
    ('design-review', 'Thread'),
    ('onboarding', 'Thread'),
)

CLOSED_MESSAGE_LINES = (
    'Quill line one',
    'Vesper line two',
)
CLOSED_SEARCH_TEXT = 'Bramble query'

COMPLETION_TARGET = 'yard_ui::text_input::completion'
ALLOWED_CLOSE_REASONS = frozenset({
    'accept',
    'escape',
    'blur',
    'left',
    'empty',
    'whitespace',
    'long',
    'set-text',
    'read-only',
    'composition',
})
FORBIDDEN_LOG_KEYS = frozenset({
    'query',
    'text',
    'label',
    'detail',
    'insert',
    'item',
    'id',
})

# Literal case-insensitive strings that must never appear in any log stream.
COMMON_LITERAL_SENTINELS = (
    '@ada',
    '@alan',
    '@grace',
    '@linus',
    '@margaret',
    '@barbara',
    '@ken',
    '#release-notes',
    '#login-bug',
    '#design-review',
    '#onboarding',
    'release-notes',
    'login-bug',
    'design-review',
    'onboarding',
    'Mathematician',
    'Compiler pioneer',
    'Software engineer',
    'Computer scientist',
    'Systems programmer',
)

# Word-boundary regexes catch leaked item labels without colliding with words like
# "adapter", "token", or "balance" in unrelated framework logs.
COMMON_WORD_SENTINELS = (
    'Ada',
    'Alan',
    'Grace',
    'Linus',
    'Margaret',
    'Barbara',
    'Ken',
    'Researcher',
)

CASE_LITERAL_SENTINELS = {
    'open': ('Hi @', 'Hi @a'),
    'keys': ('Hi @', 'Hi @a', 'Hi @alan', 'Hi @a @a', 'Hi @a @ad'),
    'pending': (),
    'closed-keys': (
        'Quill',
        'Vesper',
        'Bramble',
        'Quill line one',
        'Vesper line two',
        'Bramble query',
    ),
    'dialog': (),
}

STATUS_PATTERN = re.compile(
    r'^(?:Accepted:\s*[@#][a-z0-9-]+;\s*)?(?:closed|\d+\s+items?)$'
)
OCR_TIMEOUT_EXIT = 75
MIN_PENDING_DELAY_US = 250_000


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


def by_id(rows):
    return {r['id']: r for r in rows}


def below(rows, node, ancestor):
    index = by_id(rows)
    parent = node.get('parent')
    while parent is not None:
        if parent == ancestor['id']:
            return True
        parent = index[parent].get('parent')
    return False


def find_unique(rows, name, roles, label=None, ancestor=None):
    matches = [
        r for r in rows
        if r.get('name') == name
        and r.get('role') in roles
        and (ancestor is None or below(rows, r, ancestor))
    ]
    assert len(matches) == 1, (
        f'Expected one {label or roles} named {name!r}, saw {len(matches)}: '
        f'{[(r.get("role"), r.get("name"), r.get("bounds")) for r in matches]}'
    )
    return matches[0]


def find_field(rows, name, *, ancestor=None):
    node = find_unique(rows, name, TEXT_FIELDS, 'text field', ancestor=ancestor)
    assert valid_bounds(node), f'Text field {name!r} has no valid bounds: {node}'
    return node


def find_button(rows, name):
    node = find_unique(rows, name, BUTTONS, 'button')
    assert valid_bounds(node), f'Button {name!r} has no valid bounds: {node}'
    return node


def find_status(rows):
    matches = [
        r for r in rows
        if r.get('role') in STATUSES and STATUS_PATTERN.fullmatch(status_text(r))
    ]
    assert len(matches) == 1, (
        f'Expected one completion status bar, saw {[status_text(r) for r in matches]}'
    )
    return matches[0]


def find_dialogs(rows):
    windows = is_windows_tree(rows)
    out = []
    for r in rows:
        if r.get('name') != DIALOG_NAME or r.get('role') not in DIALOGS:
            continue
        if windows and r.get('parent') is None:
            continue
        out.append(r)
    return out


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


def check_text_field_a11y(node, windows, *, expect_multiline=None):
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
        if expect_multiline is True and node.get('multiline') is not None:
            assert node.get('multiline') is True, (
                f'Expected Linux AT-SPI MULTI_LINE state on {name!r}: {node}'
            )
        if expect_multiline is False and node.get('single_line') is not None:
            assert node.get('single_line') is True, (
                f'Expected Linux AT-SPI SINGLE_LINE state on {name!r}: {node}'
            )
    return val


def popup_region_for(field_bounds, win_bounds):
    fx, fy, fw, fh = field_bounds
    wx, wy, ww, wh = win_bounds
    win_right = wx + ww
    win_bottom = wy + wh
    space_below = win_bottom - (fy + fh)
    space_above = fy - wy
    rx = max(wx, fx - 8)
    rw = min(max(fw, 380), max(1, win_right - rx))
    if space_below >= 220 or space_below >= space_above:
        ry = fy + fh
        rh = min(300, max(120, win_bottom - ry))
        return [rx, ry, rw, rh], 'below'
    rh = min(300, max(120, fy - wy))
    ry = max(wy, fy - rh)
    return [rx, ry, rw, rh], 'above'


def check_closed_completion(rows, field, *, expect_focused=False):
    lists = [r for r in rows if r.get('role') in LISTBOXES]
    options = [r for r in rows if r.get('role') in OPTIONS]
    assert not lists, f'Expected no completion ListBox while closed, saw {lists}'
    assert not options, f'Expected no completion ListBoxOption while closed, saw {options}'
    assert field.get('expanded') is not True, (
        f'Field {field.get("name")!r} must not be marked expanded while list is closed'
    )
    if expect_focused:
        assert field.get('focused') is True, (
            f'Expected native focus on {field.get("name")!r} while list is closed, got {field}'
        )


def check_open_completion(rows, field, expected_items, selected_index, windows):
    all_lists = [r for r in rows if r.get('role') in LISTBOXES]
    assert len(all_lists) == 1, (
        f'Expected one open completion ListBox, saw {len(all_lists)}: {all_lists}'
    )
    listbox = all_lists[0]
    assert listbox.get('parent') == field['id'], (
        f'Expected completion ListBox to be a direct child of {field.get("name")!r} '
        f'(id={field["id"]}), saw parent={listbox.get("parent")}'
    )

    all_options = [r for r in rows if r.get('role') in OPTIONS]
    assert all(opt.get('parent') == listbox['id'] for opt in all_options), (
        f'Every ListBoxOption must belong directly to the ListBox (id={listbox["id"]}), '
        f'saw parents={[opt.get("parent") for opt in all_options]}'
    )

    expected_labels = [label for label, _ in expected_items]
    observed_labels = [opt.get('name') for opt in all_options]
    assert observed_labels == expected_labels, (
        f'Expected completion options {expected_labels}, saw {observed_labels}'
    )

    total = len(expected_items)
    for idx, (opt, (label, detail)) in enumerate(zip(all_options, expected_items)):
        is_sel = idx == selected_index
        assert opt.get('selected') is is_sel, (
            f'Option {idx} ({label!r}) expected selected={is_sel}, saw {opt.get("selected")}'
        )
        assert opt.get('focused') is is_sel, (
            f'Option {idx} ({label!r}) expected active-descendant focused={is_sel}, '
            f'saw {opt.get("focused")}'
        )
        assert opt.get('position') == idx + 1, (
            f'Option {idx} ({label!r}) expected 1-based position {idx + 1}, saw {opt.get("position")}'
        )
        assert opt.get('size') == total, (
            f'Option {idx} ({label!r}) expected set size {total}, saw {opt.get("size")}'
        )
        assert opt.get('description') == detail, (
            f'Option {idx} ({label!r}) expected description {detail!r}, saw {opt.get("description")!r}'
        )

    if windows:
        assert field.get('expanded') is True, (
            f'Expected Windows UIA ExpandCollapseState Expanded on {field.get("name")!r}: {field}'
        )
        ctrl = field.get('controller_for')
        if ctrl is not None:
            assert any(role in LISTBOXES for role in ctrl), (
                f'Expected Windows UIA ControllerFor to reference ListBox, saw {ctrl}'
            )
    else:
        ctrl = field.get('controller_for')
        if ctrl is not None:
            assert any(role in LISTBOXES for role in ctrl), (
                f'Expected Linux AT-SPI CONTROLLER_FOR to reference ListBox, saw {ctrl}'
            )

    return listbox, all_options


def core_nodes(rows):
    windows = is_windows_tree(rows)
    msg = find_field(rows, MESSAGE_NAME)
    search = find_field(rows, SEARCH_NAME)
    open_dialog = find_button(rows, OPEN_DIALOG_NAME)
    status = find_status(rows)
    msg_val = check_text_field_a11y(msg, windows, expect_multiline=True)
    search_val = check_text_field_a11y(search, windows, expect_multiline=False)
    win_bounds = find_window_bounds(rows)
    return {
        'windows': windows,
        'win_bounds': win_bounds,
        'message': msg,
        'message_bounds': valid_bounds(msg),
        'message_value': msg_val,
        'search': search,
        'search_bounds': valid_bounds(search),
        'search_value': search_val,
        'open_dialog': open_dialog,
        'open_dialog_bounds': valid_bounds(open_dialog),
        'status': status,
        'status_text': status_text(status),
    }


def check_tree(rows, phase, refs=None):
    refs = refs or {}
    info = core_nodes(rows)
    windows = info['windows']
    msg = info['message']
    search = info['search']
    open_dialog = info['open_dialog']
    st = info['status_text']
    msg_val = info['message_value']
    search_val = info['search_value']
    dialogs = find_dialogs(rows)
    msg_popup, msg_side = popup_region_for(info['message_bounds'], info['win_bounds'])

    if phase == 'initial':
        assert msg_val == '', f'Expected empty Message initially, got {msg_val!r}'
        assert search_val == '', f'Expected empty Search initially, got {search_val!r}'
        assert st == 'closed', f'Expected initial status "closed", got {st!r}'
        assert not dialogs, f'Expected no dialog initially, saw {dialogs}'
        check_closed_completion(rows, msg)
        return info

    if phase == 'message-focused':
        assert msg_val == '', f'Expected empty Message when focused, got {msg_val!r}'
        assert st == 'closed', f'Expected status "closed" before trigger, got {st!r}'
        check_closed_completion(rows, msg, expect_focused=True)
        assert search.get('focused') is False, 'Search must not be focused when Message is focused'
        return {**info, 'popup_box': msg_popup, 'popup_side': msg_side}

    if phase == 'open-at':
        assert msg_val == 'Hi @', f'Expected Message value "Hi @", got {msg_val!r}'
        assert st == '7 items', f'Expected status "7 items", got {st!r}'
        check_open_completion(rows, msg, PEOPLE, 0, windows)
        assert msg_side == 'below', f'Expected popup below Message, got side={msg_side!r}'
        return {**info, 'popup_box': msg_popup, 'popup_side': msg_side}

    if phase == 'open-at-a':
        assert msg_val == 'Hi @a', f'Expected Message value "Hi @a", got {msg_val!r}'
        assert st == '5 items', f'Expected status "5 items", got {st!r}'
        check_open_completion(rows, msg, PEOPLE_FILTER_A, 0, windows)
        return {**info, 'popup_box': msg_popup, 'popup_side': msg_side}

    if phase == 'keys-open':
        assert msg_val == 'Hi @a', f'Expected Message value "Hi @a", got {msg_val!r}'
        assert st == '5 items', f'Expected status "5 items", got {st!r}'
        check_open_completion(rows, msg, PEOPLE_FILTER_A, 0, windows)
        return {**info, 'popup_box': msg_popup, 'popup_side': msg_side}

    if phase == 'keys-down':
        assert msg_val == 'Hi @a', f'Expected Message value "Hi @a" after Down, got {msg_val!r}'
        assert st == '5 items', f'Expected status "5 items" after Down, got {st!r}'
        check_open_completion(rows, msg, PEOPLE_FILTER_A, 1, windows)
        return {**info, 'popup_box': msg_popup, 'popup_side': msg_side}

    if phase == 'keys-accepted':
        assert msg_val == 'Hi @alan ', (
            f'Expected Message value "Hi @alan " (with trailing space) after Enter, got {msg_val!r}'
        )
        assert st == 'Accepted: @alan; closed', (
            f'Expected status "Accepted: @alan; closed", got {st!r}'
        )
        check_closed_completion(rows, msg, expect_focused=True)
        return {**info, 'popup_box': msg_popup, 'popup_side': msg_side}

    if phase == 'keys-undone':
        assert msg_val == 'Hi @a', f'Expected Ctrl+Z undo to restore "Hi @a", got {msg_val!r}'
        assert st == 'Accepted: @alan; closed', (
            f'Expected status to remain "Accepted: @alan; closed" after undo, got {st!r}'
        )
        check_closed_completion(rows, msg, expect_focused=True)
        return info

    if phase == 'keys-reopened':
        assert msg_val == 'Hi @a @a', f'Expected Message value "Hi @a @a", got {msg_val!r}'
        assert st == 'Accepted: @alan; 5 items', (
            f'Expected status "Accepted: @alan; 5 items", got {st!r}'
        )
        check_open_completion(rows, msg, PEOPLE_FILTER_A, 0, windows)
        return {**info, 'popup_box': msg_popup, 'popup_side': msg_side}

    if phase == 'keys-escaped':
        assert msg_val == 'Hi @a @a', (
            f'Escape must close list without changing text "Hi @a @a", got {msg_val!r}'
        )
        assert st == 'Accepted: @alan; closed', (
            f'Expected status "Accepted: @alan; closed" after Escape, got {st!r}'
        )
        check_closed_completion(rows, msg, expect_focused=True)
        return info

    if phase == 'keys-after-escape-d':
        assert msg_val == 'Hi @a @ad', (
            f'Expected Message value "Hi @a @ad" after typing d, got {msg_val!r}'
        )
        assert st == 'Accepted: @alan; closed', (
            f'Typing d after Escape must not reopen completion list, status={st!r}'
        )
        check_closed_completion(rows, msg, expect_focused=True)
        return info

    if phase == 'pending-immediate':
        assert msg_val == '#', f'Expected Message value "#" immediately after typing, got {msg_val!r}'
        assert st == 'closed', (
            f'Expected status "closed" immediately after typing # (before 300ms lookup), got {st!r}'
        )
        check_closed_completion(rows, msg, expect_focused=True)
        return {**info, 'popup_box': msg_popup, 'popup_side': msg_side}

    if phase == 'pending-ready':
        assert msg_val == '#', f'Expected Message value "#" when threads arrive, got {msg_val!r}'
        assert st == '4 items', f'Expected status "4 items" once threads arrive, got {st!r}'
        check_open_completion(rows, msg, THREADS, 0, windows)
        return {**info, 'popup_box': msg_popup, 'popup_side': msg_side}

    if phase == 'pending-accepted':
        assert msg_val == '#release-notes ', (
            f'Expected Tab to insert "#release-notes " (with trailing space), got {msg_val!r}'
        )
        assert st == 'Accepted: #release-notes; closed', (
            f'Expected status "Accepted: #release-notes; closed", got {st!r}'
        )
        check_closed_completion(rows, msg, expect_focused=True)
        assert search.get('focused') is False, (
            'Tab completion insert must keep focus in Message and never move it to Search'
        )
        assert open_dialog.get('focused') is False, (
            'Tab completion insert must keep focus in Message'
        )
        return {**info, 'popup_box': msg_popup, 'popup_side': msg_side}

    if phase == 'closed-message-newline':
        init = core_nodes(refs['initial'])
        expected = '\n'.join(CLOSED_MESSAGE_LINES)
        assert msg_val == expected, f'Expected newline in Message {expected!r}, got {msg_val!r}'
        assert st == 'closed', f'Expected status "closed" with no trigger, got {st!r}'
        check_closed_completion(rows, msg, expect_focused=True)
        init_h = init['message_bounds'][3]
        now_h = info['message_bounds'][3]
        assert now_h >= init_h + 12, (
            f'Expected Enter newline to grow auto-height Message: initial={init_h}, now={now_h}'
        )
        return info

    if phase == 'closed-search-focused':
        assert search_val == CLOSED_SEARCH_TEXT, (
            f'Expected Search value {CLOSED_SEARCH_TEXT!r}, got {search_val!r}'
        )
        assert st == 'closed', f'Expected status "closed", got {st!r}'
        check_closed_completion(rows, search, expect_focused=True)
        assert msg.get('focused') is False, 'Message must not hold focus while Search is focused'
        return info

    if phase == 'closed-search-tabbed':
        assert search_val == CLOSED_SEARCH_TEXT, (
            f'Tab with no list must not change Search text: expected {CLOSED_SEARCH_TEXT!r}, got {search_val!r}'
        )
        assert st == 'closed', f'Expected status "closed" after Tab in Search, got {st!r}'
        check_closed_completion(rows, search, expect_focused=False)
        assert search.get('focused') is False, (
            'Tab in Search with no completion list must move focus out of Search'
        )
        assert open_dialog.get('focused') is True, (
            f'Expected Tab from Search to move focus to {OPEN_DIALOG_NAME!r} button, '
            f'focused={[r.get("name") for r in rows if r.get("focused")]}'
        )
        return info

    if phase in ('dialog-open', 'dialog-list-open', 'dialog-list-closed'):
        assert len(dialogs) == 1, f'Expected one {DIALOG_NAME!r} dialog, saw {len(dialogs)}'
        dialog = dialogs[0]
        dialog_bounds = valid_bounds(dialog)
        assert dialog_bounds, f'Dialog {DIALOG_NAME!r} has no valid bounds: {dialog}'
        if windows and dialog.get('aria_role'):
            assert dialog['aria_role'] == 'dialog', (
                f'Expected UIA AriaRole "dialog" on {DIALOG_NAME!r}, got {dialog.get("aria_role")!r}'
            )
        person = find_field(rows, PERSON_NAME, ancestor=dialog)
        person_val = check_text_field_a11y(person, windows, expect_multiline=False)
        person_bounds = valid_bounds(person)
        popup_box, popup_side = popup_region_for(person_bounds, info['win_bounds'])
        extra = {
            **info,
            'dialog': dialog,
            'dialog_bounds': dialog_bounds,
            'person': person,
            'person_bounds': person_bounds,
            'person_value': person_val,
            'popup_box': popup_box,
            'popup_side': popup_side,
        }
        if phase == 'dialog-open':
            assert person_val == '', f'Expected empty Person input on open, got {person_val!r}'
            assert st == 'closed', f'Expected status "closed" on dialog open, got {st!r}'
            check_closed_completion(rows, person, expect_focused=True)
            return extra
        if phase == 'dialog-list-open':
            assert person_val == '@', f'Expected Person value "@", got {person_val!r}'
            assert st == '7 items', f'Expected status "7 items" in dialog, got {st!r}'
            check_open_completion(rows, person, PEOPLE, 0, windows)
            return extra
        assert person_val == '@', (
            f'First Escape must close only the list and leave Person value "@", got {person_val!r}'
        )
        assert st == 'closed', f'Expected status "closed" after first Escape, got {st!r}'
        check_closed_completion(rows, person, expect_focused=True)
        return extra

    if phase == 'dialog-closed':
        assert not dialogs, f'Second Escape must close {DIALOG_NAME!r} dialog, still saw {dialogs}'
        person_left = [r for r in rows if r.get('name') == PERSON_NAME and r.get('role') in TEXT_FIELDS]
        assert not person_left, f'Person input must leave tree after dialog closes, saw {person_left}'
        assert st == 'closed', f'Expected status "closed" after dialog closes, got {st!r}'
        check_closed_completion(rows, msg)
        return info

    raise AssertionError(f'Unknown text-completion phase {phase!r}')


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

    # Sample interior pixels so modal backdrops or raised-frame drop shadows on
    # the outer border cannot skew dark-vs-light surface detection.
    step_y = max(1, crop_h // 24)
    step_x = max(1, crop_w // 24)
    samples = [
        pixels[y][x]
        for y in range(0, crop_h, step_y)
        for x in range(0, crop_w, step_x)
    ]
    rs = sorted(p[0] for p in samples)
    gs = sorted(p[1] for p in samples)
    bs = sorted(p[2] for p in samples)
    mid = len(samples) // 2
    bg = (rs[mid], gs[mid], bs[mid])
    lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
    if lum < 128.0:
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
    output = run_ocr(command) if timeout is None else subprocess.check_output(
        command, encoding='utf-8', stderr=subprocess.DEVNULL, timeout=timeout)
    image.with_suffix('.txt').write_text(output, encoding='utf-8')
    normalized = ' '.join(output.split())
    missing = [pat for pat in present if not re.search(pat, normalized, re.IGNORECASE)]
    unwanted = [pat for pat in absent if re.search(pat, normalized, re.IGNORECASE)]
    if missing or unwanted:
        raise AssertionError(
            f'{image.name} OCR mismatch: missing={missing}, unwanted={unwanted}; observed={normalized!r}'
        )
    return normalized


def diff_images_bbox(a_path, b_path, min_changed=500, region=None, origin=(0, 0)):
    wa, ha, ca, ra = read_png(a_path)
    wb, hb, cb, rb = read_png(b_path)
    w, h = min(wa, wb), min(ha, hb)
    ox, oy = int(origin[0]), int(origin[1])
    if region is not None:
        rx, ry, rw, rh = [int(v) for v in region]
        x0 = max(0, min(w - 1, rx - ox))
        y0 = max(0, min(h - 1, ry - oy))
        x1 = max(x0 + 1, min(w, rx - ox + rw))
        y1 = max(y0 + 1, min(h, ry - oy + rh))
    else:
        x0, y0, x1, y1 = 0, 0, w, h
    changed = 0
    min_x, min_y = x1, y1
    max_x, max_y = -1, -1
    for y in range(y0, y1):
        row_a, row_b = ra[y], rb[y]
        for x in range(x0, x1):
            oa, ob = x * ca, x * cb
            da = (row_a[oa], row_a[oa + 1], row_a[oa + 2]) if ca >= 3 else (row_a[oa],) * 3
            db = (row_b[ob], row_b[ob + 1], row_b[ob + 2]) if cb >= 3 else (row_b[ob],) * 3
            if max(abs(u - v) for u, v in zip(da, db)) > 12:
                changed += 1
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
    assert changed >= min_changed, (
        f'Expected >= {min_changed} changed pixels between {Path(a_path).name} and '
        f'{Path(b_path).name}, found {changed}.'
    )
    bbox = (
        [ox + min_x, oy + min_y, max_x - min_x + 1, max_y - min_y + 1]
        if max_x >= min_x and max_y >= min_y
        else None
    )
    return {'changed': changed, 'bbox': bbox}


def diff_images(a_path, b_path, min_changed=500, region=None, origin=(0, 0)):
    return diff_images_bbox(
        a_path, b_path, min_changed=min_changed, region=region, origin=origin
    )['changed']


def check_popup_visual(
    before_path,
    after_path,
    field_bounds,
    popup_box,
    *,
    origin=(0, 0),
    side='below',
    min_changed=800,
    min_w=120,
    min_h=70,
):
    result = diff_images_bbox(
        before_path,
        after_path,
        min_changed=min_changed,
        region=popup_box,
        origin=origin,
    )
    bbox = result['bbox']
    assert bbox is not None, 'Popup visual diff produced no bounding box'
    bx, by, bw, bh = bbox
    fx, fy, fw, fh = [int(v) for v in field_bounds]
    assert bw >= min_w and bh >= min_h, (
        f'Expected popup visual bbox >= {min_w}x{min_h}, saw {bbox} (changed={result["changed"]}px)'
    )
    if side == 'below':
        assert by <= fy + fh + 36, (
            f'Expected popup directly below field {field_bounds}, saw changed bbox {bbox}'
        )
        assert fx - 24 <= bx <= fx + max(fw, 180), (
            f'Expected popup horizontally aligned under trigger in {field_bounds}, saw {bbox}'
        )
    else:
        assert by + bh >= fy - 36, (
            f'Expected popup directly above field {field_bounds}, saw changed bbox {bbox}'
        )
    return result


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


def scan_privacy(directory, case_slug):
    directory = Path(directory)
    literal_sentinels = COMMON_LITERAL_SENTINELS + CASE_LITERAL_SENTINELS[case_slug]
    word_patterns = [
        (word, re.compile(rf'\b{re.escape(word)}\b', re.IGNORECASE))
        for word in COMMON_WORD_SENTINELS
    ]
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
        for sentinel in literal_sentinels:
            if sentinel.casefold() in lower:
                leaks.append(f'{path.name} leaked {sentinel!r}')
        for word, pattern in word_patterns:
            if pattern.search(text):
                leaks.append(f'{path.name} leaked word {word!r}')
    assert not leaks, 'Privacy check failed: ' + '; '.join(leaks)


def extract_completion_trace(rows):
    """Extract and validate every text-completion group and step in lifecycle.jsonl."""
    all_groups_by_id = {
        r['id']: r
        for r in rows
        if r.get('kind') == 'group-start' and 'id' in r
    }
    groups = []
    group_by_id = {}
    ends_by_id = {}
    for idx, r in enumerate(rows):
        kind = r.get('kind')
        if kind == 'group-start' and r.get('name') == 'text-completion':
            pid = r.get('parent')
            seen = set()
            while pid is not None and pid not in seen:
                seen.add(pid)
                ancestor = all_groups_by_id.get(pid)
                if ancestor is None:
                    break
                assert ancestor.get('name') != 'text-completion', (
                    f'text-completion group must not nest inside another text-completion '
                    f'group (ancestor id={pid}), saw {r}'
                )
                pid = ancestor.get('parent')
            fields = r.get('fields') or {}
            assert set(fields.keys()) == {'trigger'}, (
                f'text-completion group must carry only {{trigger}}, saw {fields}'
            )
            trigger = fields['trigger']
            assert isinstance(trigger, str) and trigger in ('@', '#'), (
                f'Unexpected text-completion trigger {trigger!r}'
            )
            entry = {
                'index': idx,
                'id': r['id'],
                't': r.get('t'),
                'trigger': trigger,
                'items': [],
                'accepts': [],
                'closes': [],
                'queries': [],
            }
            groups.append(entry)
            group_by_id[r['id']] = entry
        elif kind == 'group-end' and r.get('id') in group_by_id:
            ends_by_id[r['id']] = r

    orphan_queries = []
    completion_lines = []
    for idx, r in enumerate(rows):
        if r.get('kind') != 'line':
            continue
        target = r.get('target') or ''
        msg = r.get('message') or ''
        is_completion_line = (
            target == COMPLETION_TARGET
            or msg.startswith('text-completion')
        )
        if not is_completion_line:
            continue
        completion_lines.append((idx, r))
        assert r.get('level') not in ('WARN', 'ERROR'), (
            f'Unexpected completion {r.get("level")} log: {r}'
        )
        assert target == COMPLETION_TARGET, (
            f'Unexpected text-completion target {target!r}: {r}'
        )
        fields = r.get('fields') or {}
        bad_keys = FORBIDDEN_LOG_KEYS.intersection(fields.keys())
        assert not bad_keys, f'Forbidden privacy fields {sorted(bad_keys)} in completion log: {r}'

        gid = r.get('group')
        if msg == 'text-completion-items':
            assert r.get('level') == 'DEBUG', f'text-completion-items must be DEBUG: {r}'
            assert gid in group_by_id, f'text-completion-items outside text-completion group: {r}'
            assert set(fields.keys()) == {'count'}, f'Unexpected fields on text-completion-items: {fields}'
            cnt = fields['count']
            assert isinstance(cnt, int) and not isinstance(cnt, bool) and cnt >= 1, (
                f'Invalid text-completion-items count: {cnt!r}'
            )
            group_by_id[gid]['items'].append((idx, cnt))
        elif msg == 'text-completion-accept':
            assert r.get('level') == 'DEBUG', f'text-completion-accept must be DEBUG: {r}'
            assert gid in group_by_id, f'text-completion-accept outside text-completion group: {r}'
            assert set(fields.keys()) == {'index'}, f'Unexpected fields on text-completion-accept: {fields}'
            val = fields['index']
            assert isinstance(val, int) and not isinstance(val, bool) and val >= 0, (
                f'Invalid text-completion-accept index: {val!r}'
            )
            group_by_id[gid]['accepts'].append((idx, val))
        elif msg == 'text-completion-close':
            assert r.get('level') == 'DEBUG', f'text-completion-close must be DEBUG: {r}'
            assert gid in group_by_id, f'text-completion-close outside text-completion group: {r}'
            assert set(fields.keys()) == {'reason'}, f'Unexpected fields on text-completion-close: {fields}'
            reason = fields['reason']
            assert reason in ALLOWED_CLOSE_REASONS, (
                f'Unexpected text-completion-close reason {reason!r}'
            )
            group_by_id[gid]['closes'].append((idx, reason))
        elif msg == 'text-completion query':
            assert r.get('level') == 'TRACE', f'text-completion query must be TRACE: {r}'
            assert set(fields.keys()) == {'count'}, f'Unexpected fields on text-completion query: {fields}'
            cnt = fields['count']
            assert isinstance(cnt, int) and not isinstance(cnt, bool) and cnt >= 0, (
                f'Invalid text-completion query count: {cnt!r}'
            )
            if gid in group_by_id:
                group_by_id[gid]['queries'].append((idx, r.get('t'), cnt))
            else:
                orphan_queries.append((idx, r.get('t'), cnt))
        elif msg == 'text-completion stale pending dropped':
            assert r.get('level') == 'DEBUG', f'stale pending drop must be DEBUG: {r}'
            assert set(fields.keys()) == {'reason'}, f'Unexpected fields on stale pending drop: {fields}'
        else:
            raise AssertionError(f'Unexpected text-completion trace line: {r}')

    for g in groups:
        end = ends_by_id.get(g['id'])
        assert end is not None and end.get('outcome') == 'success', (
            f'text-completion group {g["id"]} did not end cleanly: end={end}'
        )
        g['end_index'] = next(
            i for i, r in enumerate(rows) if r.get('kind') == 'group-end' and r.get('id') == g['id']
        )

    return groups, orphan_queries, completion_lines


def trace_check(directory, case_slug, os_name=None):
    directory = Path(directory)
    home = directory / 'home'
    resolved_os = os_name or ('windows' if os.name == 'nt' else 'linux')
    os.environ.setdefault('RESULTS', str(directory.resolve().parent))
    from results import diagnostic_check

    detail, failed, _, restarts, _ = diagnostic_check(
        directory.name,
        resolved_os,
        None,
        (),
        check_trace_errors=True,
        home=home,
        check_warnings=True,
    )
    assert not failed and not restarts, detail

    assert case_slug in CASE_LITERAL_SENTINELS, f'Unknown text-completion case slug {case_slug!r}'
    scan_privacy(directory, case_slug)

    rows = load_trace(directory)
    all_groups = [(idx, r) for idx, r in enumerate(rows) if r.get('kind') == 'group-start']

    def matching_groups(name, **fields):
        return [
            (idx, g) for idx, g in all_groups
            if g.get('name') == name
            and all(g.get('fields', {}).get(k) == v for k, v in fields.items())
        ]

    assert matching_groups('text-area-tour-init'), 'Expected text-area-tour-init group'
    groups, orphan_queries, completion_lines = extract_completion_trace(rows)

    if case_slug == 'open':
        assert len(groups) == 1, f'Expected 1 text-completion group in complete-open, saw {groups}'
        g = groups[0]
        assert g['trigger'] == '@', f'Expected @ trigger, saw {g["trigger"]!r}'
        counts = [c for _, c in g['items']]
        assert counts == [7, 5], f'Expected text-completion-items counts [7, 5], saw {counts}'
        query_counts = [c for _, _, c in g['queries']]
        assert query_counts == [7, 5], (
            f'Expected TRACE text-completion query counts [7, 5], saw {query_counts}'
        )
        assert not g['accepts'], f'complete-open must not accept any item, saw {g["accepts"]}'
        closes = [r for _, r in g['closes']]
        assert closes == ['blur'], (
            f'Expected clean window close to close open list with reason="blur", saw {closes}'
        )
        return

    if case_slug == 'keys':
        assert len(groups) == 2, (
            f'Expected 2 text-completion groups in complete-keys (accept then escape, '
            f'and none after typing d), saw {len(groups)}: {groups}'
        )
        g1, g2 = groups
        assert g1['trigger'] == '@' and g2['trigger'] == '@'
        assert [c for _, c in g1['items']] == [7, 5], (
            f'Group 1 expected items [7, 5], saw {g1["items"]}'
        )
        assert [v for _, v in g1['accepts']] == [1], (
            f'Group 1 expected accept index [1] (Alan), saw {g1["accepts"]}'
        )
        assert [r for _, r in g1['closes']] == ['accept'], (
            f'Group 1 expected close reason ["accept"], saw {g1["closes"]}'
        )

        undos = [
            idx for idx, _ in matching_groups('text-area-edit', kind='undo')
            if g1['end_index'] < idx < g2['index']
        ]
        assert undos, 'Expected text-area-edit{kind=undo} between Group 1 accept and Group 2 reopen'

        assert [c for _, c in g2['items']] == [7, 5], (
            f'Group 2 expected items [7, 5], saw {g2["items"]}'
        )
        assert not g2['accepts'], f'Group 2 must not accept any item, saw {g2["accepts"]}'
        assert [r for _, r in g2['closes']] == ['escape'], (
            f'Group 2 expected close reason ["escape"], saw {g2["closes"]}'
        )
        return

    if case_slug == 'pending':
        assert len(groups) == 1, f'Expected 1 text-completion group in complete-pending, saw {groups}'
        g = groups[0]
        assert g['trigger'] == '#', f'Expected # trigger, saw {g["trigger"]!r}'
        prior_pending = [
            (idx, t, cnt) for idx, t, cnt in orphan_queries
            if idx < g['index'] and cnt == 0
        ]
        assert prior_pending, (
            f'Expected TRACE text-completion query{{count=0}} while pending lookup ran before '
            f'text-completion group opened; orphan_queries={orphan_queries}'
        )
        pending_t = prior_pending[-1][1]
        group_t = g['t']
        if isinstance(pending_t, int) and isinstance(group_t, int):
            delay_us = group_t - pending_t
            assert delay_us >= MIN_PENDING_DELAY_US, (
                f'Expected >= {MIN_PENDING_DELAY_US}us delay between pending # query and list open, '
                f'saw {delay_us}us'
            )
        assert [c for _, c in g['items']] == [4], (
            f'Expected text-completion-items count [4], saw {g["items"]}'
        )
        assert [v for _, v in g['accepts']] == [0], (
            f'Expected text-completion-accept index [0] (#release-notes), saw {g["accepts"]}'
        )
        assert [r for _, r in g['closes']] == ['accept'], (
            f'Expected text-completion-close reason ["accept"], saw {g["closes"]}'
        )
        return

    if case_slug == 'closed-keys':
        assert not groups, f'complete-closed-keys must not open any text-completion group, saw {groups}'
        assert not completion_lines, (
            f'complete-closed-keys must emit zero completion trace lines, saw {completion_lines}'
        )
        newlines = matching_groups('text-area-edit', kind='newline')
        assert newlines, 'Expected text-area-edit{kind=newline} when pressing Enter with list closed'
        return

    if case_slug == 'dialog':
        assert len(groups) == 1, f'Expected 1 text-completion group in complete-dialog, saw {groups}'
        g = groups[0]
        assert g['trigger'] == '@', f'Expected @ trigger in dialog, saw {g["trigger"]!r}'
        assert [c for _, c in g['items']] == [7], (
            f'Expected text-completion-items count [7] in dialog, saw {g["items"]}'
        )
        assert not g['accepts'], f'complete-dialog must not accept any item, saw {g["accepts"]}'
        assert [r for _, r in g['closes']] == ['escape'], (
            f'Expected text-completion-close reason ["escape"] in dialog, saw {g["closes"]}'
        )
        return

    raise AssertionError(f'Unknown text-completion case slug {case_slug!r}')


def parse_refs(args):
    refs = {}
    i = 0
    while i < len(args):
        if args[i] == '--ref':
            key, path = args[i + 1].split('=', 1)
            refs[key] = json.loads(Path(path).read_text(encoding='utf-8-sig'))
            i += 2
        else:
            raise SystemExit(f'Unexpected argument {args[i]!r}')
    return refs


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
        refs = parse_refs(sys.argv[4:])
        rows = json.loads(path.read_text(encoding='utf-8-sig'))
        info = check_tree(rows, phase, refs=refs)
        summary = {
            'phase': phase,
            'status': info['status_text'],
            'message_bounds': info['message_bounds'],
            'search_bounds': info['search_bounds'],
            'open_dialog_bounds': info['open_dialog_bounds'],
        }
        for key in ('dialog_bounds', 'person_bounds', 'popup_box', 'popup_side'):
            if key in info:
                summary[key] = info[key]
        print(json.dumps(summary))
    elif cmd == 'crop-ocr':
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
        a_path, b_path = sys.argv[2], sys.argv[3]
        min_changed = int(sys.argv[4])
        region = parse_box(sys.argv[5]) if len(sys.argv) > 5 else None
        origin = parse_origin(sys.argv[6]) if len(sys.argv) > 6 else (0, 0)
        res = diff_images_bbox(a_path, b_path, min_changed=min_changed, region=region, origin=origin)
        print(json.dumps(res))
    elif cmd == 'check-popup-visual':
        # check-popup-visual <before> <after> <field_box> <popup_box> <origin> <side> [min_changed] [min_h]
        before_path, after_path = sys.argv[2], sys.argv[3]
        field_box = parse_box(sys.argv[4])
        popup_box = parse_box(sys.argv[5])
        origin = parse_origin(sys.argv[6])
        side = sys.argv[7]
        min_changed = int(sys.argv[8]) if len(sys.argv) > 8 else 800
        min_h = int(sys.argv[9]) if len(sys.argv) > 9 else 70
        res = check_popup_visual(
            before_path,
            after_path,
            field_box,
            popup_box,
            origin=origin,
            side=side,
            min_changed=min_changed,
            min_h=min_h,
        )
        print(json.dumps(res))
    elif cmd == 'trace':
        os_name = sys.argv[4] if len(sys.argv) > 4 else None
        trace_check(sys.argv[2], sys.argv[3], os_name=os_name)
        print(f'Verified text-completion trace for {sys.argv[3]}.')
    else:
        raise SystemExit(f'Unknown command {cmd!r}')


if __name__ == '__main__':
    main()
