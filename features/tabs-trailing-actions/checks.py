"""Native AT-SPI/UIA, popup pixel geometry, and lifecycle trace checks for #82 tabs-trailing-actions."""

import json
import os
from pathlib import Path
import struct
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import display_text

TABLISTS = ('page tab list', 'ControlType.Tab')
TABS = ('page tab', 'ControlType.TabItem')
BUTTONS = ('push button', 'ControlType.Button')
HEADINGS = ('heading', 'ControlType.Text')
STATUSES = ('status bar', 'ControlType.StatusBar')

TAB_A = 'Tabs bar actions: a'
TAB_B = 'Tabs bar actions: b'
TAB_C = 'Tabs bar actions: c'
INITIAL_TABS = [TAB_A, TAB_B, TAB_C]
DROP1_TABS = [TAB_B, TAB_C, TAB_A]
DROP2_TABS = [TAB_C, TAB_A, TAB_B]


def by_id(rows):
    return {row['id']: row for row in rows}


def below(rows, node, ancestor):
    index = by_id(rows)
    parent = node.get('parent')
    seen = set()
    while parent is not None and parent not in seen:
        if parent == ancestor['id']:
            return True
        seen.add(parent)
        parent_row = index.get(parent)
        parent = parent_row.get('parent') if parent_row else None
    return False


def valid_bounds(node):
    b = node.get('bounds')
    if isinstance(b, (list, tuple)) and len(b) == 4 and b[2] > 0 and b[3] > 0:
        return [int(b[0]), int(b[1]), int(b[2]), int(b[3])]
    return None


def one(rows, name, roles, ancestor=None):
    matches = [
        r for r in rows
        if r.get('name') == name
        and r.get('role') in roles
        and (ancestor is None or below(rows, r, ancestor))
    ]
    assert len(matches) == 1, f'Expected one {roles} named {name!r}, saw {len(matches)}'
    return matches[0]


def find_tab_bar(rows):
    bars = [r for r in rows if r.get('role') in TABLISTS]
    assert len(bars) == 1, f'Expected one tab bar ({TABLISTS}), saw {len(bars)}'
    bar = bars[0]
    assert valid_bounds(bar), f'Tab bar has no valid bounds: {bar}'
    return bar


def tabs_in_bar(rows, tab_bar):
    return [r for r in rows if r.get('role') in TABS and below(rows, r, tab_bar)]


def assert_no_nowhere(rows):
    leaked = [
        r for r in rows
        if any(
            'nowhere' in str(r.get(field) or '').casefold()
            for field in ('name', 'text', 'value', 'description')
        )
    ]
    assert not leaked, f'Nowhere item must never appear in accessibility tree: {leaked}'


def status_text(row):
    return row.get('name') or row.get('text') or ''


def assert_count_status(rows, expected_count):
    expected = f'Count: {expected_count}'
    statuses = [
        r for r in rows
        if r.get('role') in STATUSES and status_text(r).startswith('Count: ')
    ]
    assert len(statuses) == 1, (
        f'Expected one status bar reading {expected!r}, saw {[status_text(s) for s in statuses]}'
    )
    actual = status_text(statuses[0])
    assert actual == expected, f'Expected card a status {expected!r}, saw {actual!r}'
    return statuses[0]


def popup_elements(rows, options_btn):
    headlines = [
        r for r in rows
        if r.get('role') in HEADINGS
        and display_text(r) == 'Options'
        and not below(rows, r, options_btn)
    ]
    sections = [
        r for r in rows
        if r.get('role') in HEADINGS and display_text(r) == 'Count item'
    ]
    hide_btns = [r for r in rows if r.get('role') in BUTTONS and r.get('name') == 'Hide Count']
    show_btns = [r for r in rows if r.get('role') in BUTTONS and r.get('name') == 'Show Count']
    return headlines, sections, hide_btns, show_btns


def assert_popup_absent(rows, options_btn):
    headlines, sections, hide_btns, show_btns = popup_elements(rows, options_btn)
    assert not headlines and not sections and not hide_btns and not show_btns, (
        f'Expected Options popup closed, saw headlines={len(headlines)}, '
        f'sections={len(sections)}, hide={len(hide_btns)}, show={len(show_btns)}'
    )


def assert_popup_open(rows, options_btn, *, button_label):
    headlines, sections, hide_btns, show_btns = popup_elements(rows, options_btn)
    assert len(headlines) == 1, f'Expected one Options popup headline, saw {len(headlines)}'
    assert len(sections) == 1, f'Expected one Count item section header, saw {len(sections)}'
    if button_label == 'Hide Count':
        assert len(hide_btns) == 1, f'Expected one Hide Count button, saw {len(hide_btns)}'
        assert not show_btns, 'Show Count must be absent while Count is shown'
        toggle_btn = hide_btns[0]
    elif button_label == 'Show Count':
        assert len(show_btns) == 1, f'Expected one Show Count button, saw {len(show_btns)}'
        assert not hide_btns, 'Hide Count must be absent while Count is hidden'
        toggle_btn = show_btns[0]
    else:
        raise AssertionError(f'Unexpected popup button label {button_label!r}')

    ob = valid_bounds(options_btn)
    hb = valid_bounds(headlines[0])
    sb = valid_bounds(sections[0])
    bb = valid_bounds(toggle_btn)
    assert ob and hb and sb and bb, (
        f'Missing bounds for popup geometry: options={ob}, headline={hb}, section={sb}, button={bb}'
    )
    opt_bottom = ob[1] + ob[3]
    opt_right = ob[0] + ob[2]
    assert hb[1] > opt_bottom, f'Popup headline {hb} must be below Options item {ob}'
    assert sb[1] > hb[1], f'Popup section {sb} must be below headline {hb}'
    assert bb[1] > sb[1], f'Popup button {bb} must be below section {sb}'

    # Card uses equal Space::S16 padding on all sides inside raised_frame border_1().
    top_inset = hb[1] - opt_bottom
    right_inset = opt_right - (sb[0] + sb[2])
    assert 8 <= top_inset <= 32, (
        f'Popup top inset {top_inset}px outside expected card padding+border below Options ({hb} vs {ob})'
    )
    assert 8 <= right_inset <= 32, (
        f'Popup right inset {right_inset}px outside expected card padding+border from Options right ({sb} vs {ob})'
    )
    assert abs(top_inset - right_inset) <= 6, (
        f'Popup not right-aligned under Options: top_inset={top_inset}px vs right_inset={right_inset}px'
    )
    assert bb[0] >= sb[0] - 2 and bb[0] + bb[2] <= sb[0] + sb[2] + 2, (
        f'Popup button {bb} outside popup card width {sb}'
    )
    return headlines[0], sections[0], toggle_btn


def assert_bar_layout(
    rows,
    *,
    expected_tabs=None,
    expect_count=True,
    expect_selected=None,
    require_tabs_left_of_items=True,
):
    assert_no_nowhere(rows)
    tab_bar = find_tab_bar(rows)
    tb_x, tb_y, tb_w, tb_h = valid_bounds(tab_bar)
    tb_right = tb_x + tb_w
    tb_bottom = tb_y + tb_h

    options_btn = one(rows, 'Options', BUTTONS)
    ob = valid_bounds(options_btn)
    assert ob, f'Options button has no valid bounds: {options_btn}'
    assert ob[1] >= tb_y - 1 and ob[1] + ob[3] <= tb_bottom + 2, (
        f'Options button {ob} must sit inside tab bar height [{tb_y}, {tb_bottom}]'
    )
    assert ob[0] + ob[2] <= tb_right + 2, (
        f'Options button {ob} extends past tab bar right edge {tb_right}'
    )
    assert tb_right - (ob[0] + ob[2]) <= 24, (
        f'Options button {ob} is not at tab bar right end {tb_right}'
    )

    count_btn = None
    if expect_count:
        count_btn = one(rows, 'Count', BUTTONS)
        cb = valid_bounds(count_btn)
        assert cb, f'Count button has no valid bounds: {count_btn}'
        assert cb[1] >= tb_y - 1 and cb[1] + cb[3] <= tb_bottom + 2, (
            f'Count button {cb} must sit inside tab bar height [{tb_y}, {tb_bottom}]'
        )
        assert cb[0] + cb[2] < ob[0], (
            f'Count button {cb} must sit strictly before Options button {ob}'
        )
        assert ob[2] > cb[2], (
            f'Options button {ob} (icon + text) must be wider than icon-only Count {cb}'
        )
        assert abs(cb[3] - ob[3]) <= 2, (
            f'Count height {cb[3]} and Options height {ob[3]} must match'
        )
        items_left = cb[0]
    else:
        assert not any(r.get('name') == 'Count' and r.get('role') in BUTTONS for r in rows), (
            'Count button must be absent after Hide Count'
        )
        items_left = ob[0]

    tabs = tabs_in_bar(rows, tab_bar)
    if expected_tabs is not None:
        names = [t.get('name') for t in tabs]
        assert names == list(expected_tabs), f'Expected tab order {expected_tabs}, saw {names}'
        if expect_selected is not None:
            selected = [t.get('name') for t in tabs if t.get('selected')]
            assert selected == [expect_selected], (
                f'Expected selected tab [{expect_selected!r}], saw {selected}'
            )
        prev_right = None
        prev_left = None
        for tab in tabs:
            b = valid_bounds(tab)
            assert b, f'Tab {tab.get("name")!r} has no valid bounds: {tab}'
            assert b[1] >= tb_y - 2 and b[1] + b[3] <= tb_bottom + 2, (
                f'Tab {tab.get("name")!r} {b} outside tab bar height [{tb_y}, {tb_bottom}]'
            )
            if prev_right is not None:
                assert b[0] > prev_left and prev_right <= b[0] + 2, (
                    f'Tabs not laid out left-to-right: prev=({prev_left}..{prev_right}) vs {tab.get("name")!r} {b}'
                )
            prev_left = b[0]
            prev_right = b[0] + b[2]
        if require_tabs_left_of_items and prev_right is not None:
            assert prev_right <= items_left + 2, (
                f'Last tab right {prev_right} overlaps trailing items starting at {items_left}'
            )

    return tab_bar, tabs, count_btn, options_btn


def check_zoom(rows, phase):
    if phase == 'zoom-card':
        button = one(rows, 'Zoom Out', BUTTONS)
        assert valid_bounds(button), 'Zoom Out has no visible bounds'
        assert not any(r['role'] in TABLISTS + TABS for r in rows), 'Expected a zoomed leaf, not tabs'
        return
    assert phase in ('zoom-initial', 'zoom-selected', 'zoom-restored'), phase
    assert not any(r['role'] in BUTTONS and r['name'] == 'Zoom Out' for r in rows), 'Still zoomed'
    tabs = tabs_in_bar(rows, find_tab_bar(rows))
    assert [t['name'] for t in tabs] == ['b', 'c'], 'Missing right-hand tabs b and c'
    expected = 'b' if phase == 'zoom-initial' else 'c'
    assert [t['name'] for t in tabs if t['selected']] == [expected], f'Expected selected tab {expected}'


def check_tree(rows, phase):
    if phase.startswith('zoom-'):
        return check_zoom(rows, phase)

    if phase == 'layout':
        _, _, _, options_btn = assert_bar_layout(
            rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A
        )
        assert_popup_absent(rows, options_btn)
        assert_count_status(rows, 0)
        return

    if phase == 'count-1':
        assert_bar_layout(rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A)
        assert_count_status(rows, 1)
        return

    if phase == 'count-2':
        assert_bar_layout(rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A)
        assert_count_status(rows, 2)
        return

    if phase == 'popup-open':
        _, _, _, options_btn = assert_bar_layout(
            rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A
        )
        assert_popup_open(rows, options_btn, button_label='Hide Count')
        return

    if phase == 'popup-hidden':
        _, _, _, options_btn = assert_bar_layout(
            rows, expected_tabs=INITIAL_TABS, expect_count=False, expect_selected=TAB_A
        )
        assert_popup_open(rows, options_btn, button_label='Show Count')
        return

    if phase == 'popup-closed':
        _, _, _, options_btn = assert_bar_layout(
            rows, expected_tabs=INITIAL_TABS, expect_count=False, expect_selected=TAB_A
        )
        assert_popup_absent(rows, options_btn)
        assert options_btn.get('focused') is True, (
            'Escape must close Options popup and return keyboard focus to Options'
        )
        return

    if phase == 'keys-tab-focused':
        _, tabs, _, options_btn = assert_bar_layout(
            rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A
        )
        assert_popup_absent(rows, options_btn)
        assert_count_status(rows, 0)
        assert tabs[0].get('focused') is True, f'{TAB_A!r} must have keyboard focus'
        return

    if phase == 'keys-count-focused':
        _, _, count_btn, options_btn = assert_bar_layout(
            rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A
        )
        assert_popup_absent(rows, options_btn)
        assert count_btn.get('focused') is True, 'Tab from selected tab must focus Count'
        return

    if phase == 'keys-count-1':
        _, _, count_btn, options_btn = assert_bar_layout(
            rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A
        )
        assert_popup_absent(rows, options_btn)
        assert_count_status(rows, 1)
        assert count_btn.get('focused') is True, 'Enter on Count must keep focus on Count'
        return

    if phase == 'keys-options-focused':
        _, _, _, options_btn = assert_bar_layout(
            rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A
        )
        assert_popup_absent(rows, options_btn)
        assert_count_status(rows, 1)
        assert options_btn.get('focused') is True, 'Tab from Count must focus Options'
        return

    if phase == 'keys-popup-open':
        _, _, _, options_btn = assert_bar_layout(
            rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A
        )
        assert_count_status(rows, 1)
        assert_popup_open(rows, options_btn, button_label='Hide Count')
        return

    if phase == 'drop-1':
        _, _, _, options_btn = assert_bar_layout(
            rows, expected_tabs=DROP1_TABS, expect_count=True
        )
        assert_popup_absent(rows, options_btn)
        return

    if phase == 'drop-2':
        _, _, _, options_btn = assert_bar_layout(
            rows, expected_tabs=DROP2_TABS, expect_count=True
        )
        assert_popup_absent(rows, options_btn)
        return

    raise AssertionError(f'Unknown tabs-trailing-actions phase {phase!r}')


def narrow_target(wide_rows):
    tab_bar, tabs, count_btn, _ = assert_bar_layout(
        wide_rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A
    )
    tb = valid_bounds(tab_bar)
    ta = valid_bounds(tabs[0])
    tc = valid_bounds(tabs[-1])
    cb = valid_bounds(count_btn)
    tabs_span = (tc[0] + tc[2]) - ta[0]
    items_w = (tb[0] + tb[2]) - cb[0]
    max_overflow_w = tabs_span + items_w - 60
    target_w = min(tb[2] - 120, int(tabs_span * 0.65 + items_w))
    if max_overflow_w >= 280:
        target_w = min(target_w, max_overflow_w)
    target_w = max(280, target_w)
    assert target_w < tabs_span + items_w - 20, (
        f'Computed narrow width {target_w} does not force tab overflow '
        f'(tabs_span={tabs_span}, items_w={items_w})'
    )
    return dict(target_w=target_w, wide_w=tb[2], tabs_span=tabs_span, items_w=items_w)


def check_narrow(wide_rows, narrow_rows):
    wide_bar, wide_tabs, wide_count, wide_options = assert_bar_layout(
        wide_rows, expected_tabs=INITIAL_TABS, expect_count=True, expect_selected=TAB_A
    )
    narrow_bar, narrow_tabs, narrow_count, narrow_options = assert_bar_layout(
        narrow_rows, expected_tabs=None, expect_count=True, require_tabs_left_of_items=False
    )

    wb = valid_bounds(wide_bar)
    nb = valid_bounds(narrow_bar)
    w_ta = valid_bounds(wide_tabs[0])
    w_tc = valid_bounds(wide_tabs[-1])
    w_cb = valid_bounds(wide_count)
    w_ob = valid_bounds(wide_options)
    n_cb = valid_bounds(narrow_count)
    n_ob = valid_bounds(narrow_options)

    assert nb[2] < wb[2] - 80, f'Window did not narrow enough: wide={wb[2]} vs narrow={nb[2]}'

    wide_tabs_span = (w_tc[0] + w_tc[2]) - w_ta[0]
    avail_for_tabs = n_cb[0] - nb[0]
    assert wide_tabs_span > avail_for_tabs + 20, (
        f'Tabs still fit after narrowing: wide_tabs_span={wide_tabs_span} vs available={avail_for_tabs}'
    )

    # Confirm the last tab overflows past Count (or is clipped/absent from bounds).
    narrow_c = [t for t in narrow_tabs if t.get('name') == TAB_C]
    if narrow_c:
        ncb = valid_bounds(narrow_c[0])
        if ncb is not None:
            assert ncb[0] + ncb[2] > n_cb[0], (
                f'Expected tab c {ncb} to overflow past Count left {n_cb[0]} when narrowed'
            )

    # Count and Options must keep their size.
    assert abs(n_cb[2] - w_cb[2]) <= 2 and abs(n_cb[3] - w_cb[3]) <= 2, (
        f'Count changed size when narrowed: wide={w_cb[2]}x{w_cb[3]} vs narrow={n_cb[2]}x{n_cb[3]}'
    )
    assert abs(n_ob[2] - w_ob[2]) <= 2 and abs(n_ob[3] - w_ob[3]) <= 2, (
        f'Options changed size when narrowed: wide={w_ob[2]}x{w_ob[3]} vs narrow={n_ob[2]}x{n_ob[3]}'
    )

    # Count and Options must keep their right-end placement and inter-item gap.
    wide_trail = (wb[0] + wb[2]) - (w_ob[0] + w_ob[2])
    narrow_trail = (nb[0] + nb[2]) - (n_ob[0] + n_ob[2])
    assert abs(narrow_trail - wide_trail) <= 3, (
        f'Options trailing inset drifted: wide={wide_trail}px vs narrow={narrow_trail}px'
    )
    wide_gap = w_ob[0] - (w_cb[0] + w_cb[2])
    narrow_gap = n_ob[0] - (n_cb[0] + n_cb[2])
    assert abs(narrow_gap - wide_gap) <= 2, (
        f'Gap between Count and Options changed: wide={wide_gap}px vs narrow={narrow_gap}px'
    )
    assert n_ob[0] < w_ob[0] - 50, (
        f'Options did not move left with narrowed bar: wide_x={w_ob[0]} vs narrow_x={n_ob[0]}'
    )


def safe_tab_grab_point(rows, tab):
    tb = valid_bounds(tab)
    assert tb, f'Tab {tab.get("name")!r} has no valid bounds'
    close_btns = [
        r for r in rows
        if r.get('role') in BUTTONS and below(rows, r, tab) and valid_bounds(r)
    ]
    if close_btns:
        close_left = min(valid_bounds(b)[0] for b in close_btns)
        if close_left > tb[0] + 16:
            return tb[0] + min(28, (close_left - tb[0]) // 2), tb[1] + tb[3] // 2
    return tb[0] + min(28, max(8, tb[2] // 3)), tb[1] + tb[3] // 2


def drop_plan(rows, step):
    if step == 1:
        tab_bar, tabs, count_btn, _ = assert_bar_layout(
            rows, expected_tabs=INITIAL_TABS, expect_count=True
        )
        source_tab = tabs[0]
        assert source_tab['name'] == TAB_A
        from_x, from_y = safe_tab_grab_point(rows, source_tab)
        cb = valid_bounds(count_btn)
        to_x = cb[0] + cb[2] // 2
        to_y = cb[1] + cb[3] // 2
        detail = f'drag {TAB_A!r} ({from_x},{from_y}) -> Count centre ({to_x},{to_y}) [Count={cb}]'
    elif step == 2:
        tab_bar, tabs, count_btn, options_btn = assert_bar_layout(
            rows, expected_tabs=DROP1_TABS, expect_count=True
        )
        source_tab = tabs[0]
        assert source_tab['name'] == TAB_B
        from_x, from_y = safe_tab_grab_point(rows, source_tab)
        cb = valid_bounds(count_btn)
        ob = valid_bounds(options_btn)
        count_right = cb[0] + cb[2]
        options_left = ob[0]
        assert options_left > count_right, (
            f'Expected a positive gap between Count {cb} and Options {ob}'
        )
        to_x = (count_right + options_left) // 2
        if options_left - count_right >= 2:
            assert count_right < to_x < options_left, (
                f'Gap midpoint {to_x} not strictly between {count_right} and {options_left}'
            )
        else:
            assert count_right <= to_x < options_left
        to_y = ((cb[1] + cb[3] // 2) + (ob[1] + ob[3] // 2)) // 2
        detail = (
            f'drag {TAB_B!r} ({from_x},{from_y}) -> Count/Options gap ({to_x},{to_y}) '
            f'[Count={cb}, Options={ob}]'
        )
    else:
        raise AssertionError(f'Unknown drop step {step!r}')

    tb = valid_bounds(tab_bar)
    for label, px, py in (('start', from_x, from_y), ('target', to_x, to_y)):
        assert tb[0] <= px < tb[0] + tb[2] and tb[1] <= py < tb[1] + tb[3], (
            f'Drop {label} ({px},{py}) outside tab bar {tb}'
        )
    return dict(from_x=from_x, from_y=from_y, to_x=to_x, to_y=to_y, detail=detail)


def read_png(path):
    data = Path(path).read_bytes()
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise AssertionError(f'{path}: not a PNG image')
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
            assert interlace == 0, f'{path}: unsupported PNG interlace={interlace}'
            if color_type == 3:
                assert bit_depth in (1, 2, 4, 8), f'{path}: unsupported indexed bit_depth={bit_depth}'
            else:
                assert bit_depth == 8, f'{path}: unsupported PNG bit_depth={bit_depth}'
        elif kind == b'PLTE':
            plte = [chunk[i:i + 3] for i in range(0, len(chunk), 3)]
        elif kind == b'IDAT':
            idat.extend(chunk)
        elif kind == b'IEND':
            break
    samples = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    assert samples is not None, f'{path}: unsupported color_type={color_type}'
    if color_type == 3:
        assert plte, f'{path}: indexed PNG missing PLTE'
    raw = zlib.decompress(bytes(idat))
    stride = (width * samples * bit_depth + 7) // 8
    bpp = max(1, (samples * bit_depth + 7) // 8)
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
            raise AssertionError(f'{path}: unsupported PNG filter {filt}')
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
    channels = 3 if color_type == 3 else samples
    return width, height, channels, rows


def pixel_rgb(rows, channels, x, y):
    row = rows[y]
    off = x * channels
    if channels in (3, 4):
        return row[off], row[off + 1], row[off + 2]
    v = row[off]
    return v, v, v


def dominant_rgb(rows, channels, width, height, x0, y0, x1, y1):
    ax = max(0, min(width - 1, int(x0)))
    bx = max(ax + 1, min(width, int(x1)))
    ay = max(0, min(height - 1, int(y0)))
    by = max(ay + 1, min(height, int(y1)))
    counts = {}
    for y in range(ay, by):
        for x in range(ax, bx):
            rgb = pixel_rgb(rows, channels, x, y)
            counts[rgb] = counts.get(rgb, 0) + 1
    assert counts, f'Empty pixel sample box ({ax},{ay})..({bx},{by})'
    return max(counts.items(), key=lambda kv: kv[1])[0]


def max_diff(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


def check_popup_pixels(before_png, after_png, rows, origin_x=0, origin_y=0):
    bw, bh, bc, brows = read_png(before_png)
    aw, ah, ac, arows = read_png(after_png)
    assert (bw, bh) == (aw, ah), f'Screenshot sizes differ: before={bw}x{bh} vs after={aw}x{ah}'

    options_btn = one(rows, 'Options', BUTTONS)
    headline, section, toggle_btn = assert_popup_open(rows, options_btn, button_label='Hide Count')

    def rel(node):
        x, y, w, h = valid_bounds(node)
        return x - origin_x, y - origin_y, w, h

    ox, oy, ow, oh = rel(options_btn)
    hx, hy, hw, hh = rel(headline)
    sx, sy, sw, sh = rel(section)
    bx, by, bw_btn, bh_btn = rel(toggle_btn)

    opt_bottom = oy + oh
    opt_right = ox + ow
    sec_right = sx + sw
    band_y0 = max(0, hy + 4)
    band_y1 = min(ah, by + bh_btn - 4)
    assert band_y1 - band_y0 >= 12, f'Popup vertical band too narrow: {band_y0}..{band_y1}'

    # Sample the popup interior right padding (between SectionHeader right and popup border).
    pad_x0 = max(0, sec_right + 2)
    pad_x1 = min(aw, sec_right + 6)
    assert pad_x1 > pad_x0, f'No right-padding sample columns at sec_right={sec_right}, width={aw}'
    popup_bg = dominant_rgb(arows, ac, aw, ah, pad_x0, band_y0, pad_x1, band_y1)
    before_bg = dominant_rgb(brows, bc, bw, bh, pad_x0, band_y0, pad_x1, band_y1)
    assert max_diff(popup_bg, before_bg) >= 5, (
        f'Popup surface {popup_bg} does not visually differ from pre-popup background {before_bg}'
    )

    def col_is_popup(x):
        matches = sum(
            1 for y in range(band_y0, band_y1)
            if max_diff(pixel_rgb(arows, ac, x, y), popup_bg) <= 4
        )
        return matches >= 0.75 * (band_y1 - band_y0)

    # Walk right from inside right padding until leaving the painted popup interior.
    last_bg_x = None
    scan_end = min(aw, opt_right + 48)
    for x in range(pad_x0, scan_end):
        if col_is_popup(x):
            last_bg_x = x
        elif last_bg_x is not None:
            break
    assert last_bg_x is not None, 'Could not locate painted popup interior right of section header'
    assert last_bg_x < aw - 1, f'Popup interior reached screenshot right edge ({aw}); cannot detect right edge'
    detected_right = last_bg_x + 2  # +1 for right border pixel, +1 for exclusive right edge

    # Walk up from above Headline until leaving the painted popup interior.
    col_x0 = max(0, sx + 8)
    col_x1 = min(aw, sec_right - 8)
    assert col_x1 - col_x0 >= 12, f'Popup horizontal band too narrow: {col_x0}..{col_x1}'

    def row_is_popup(y):
        matches = sum(
            1 for x in range(col_x0, col_x1)
            if max_diff(pixel_rgb(arows, ac, x, y), popup_bg) <= 4
        )
        return matches >= 0.75 * (col_x1 - col_x0)

    first_bg_y = None
    scan_top = max(0, opt_bottom - 24)
    for y in range(min(ah - 1, hy - 2), scan_top - 1, -1):
        if row_is_popup(y):
            first_bg_y = y
        elif first_bg_y is not None:
            break
    assert first_bg_y is not None, 'Could not locate painted popup interior above Options headline'
    detected_top = first_bg_y - 1  # -1 for top border pixel

    assert abs(detected_top - opt_bottom) <= 6, (
        f'Painted popup top {detected_top} is not under Options bottom {opt_bottom}'
    )
    assert abs(detected_right - opt_right) <= 6, (
        f'Painted popup right edge {detected_right} is not aligned with Options right edge {opt_right}'
    )
    return dict(
        detected_top=detected_top,
        detected_right=detected_right,
        options_bottom=opt_bottom,
        options_right=opt_right,
        popup_bg=list(popup_bg),
        before_bg=list(before_bg),
    )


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

    rows = load_trace(directory)
    groups = [r for r in rows if r.get('kind') == 'group-start']
    lines = [r for r in rows if r.get('kind') == 'line']
    group_by_id = {g['id']: g for g in groups}

    def matching_groups(name, **fields):
        return [
            g for g in groups
            if g.get('name') == name
            and all(g.get('fields', {}).get(k) == v for k, v in fields.items())
        ]

    def lines_in(group_id, *, level=None, message=None, **fields):
        return [
            l for l in lines
            if l.get('group') == group_id
            and (level is None or l.get('level') == level)
            and (message is None or l.get('message') == message)
            and all(l.get('fields', {}).get(k) == v for k, v in fields.items())
        ]

    if case_slug == 'zoom':
        assert matching_groups('layout-tour', case='zoom'), 'Expected layout-tour zoom case'
        operations = [g for g in groups if g['name'] in ('zoom', 'zoom-out')]
        assert [g['name'] for g in operations] == ['zoom', 'zoom-out'], 'Expected one zoom and restore'
        for group, message in zip(operations, ('zoomed', 'zoomed out')):
            assert lines_in(group['id'], message=message, node='c'), f'No {message} event for leaf c'
        return

    assert matching_groups('layout-tour', case='tab-actions'), (
        'Expected layout-tour{case=tab-actions} group'
    )

    tab_registers = matching_groups('item-register', bar='tabs')
    assert len(tab_registers) == 3, (
        f'Expected three item-register groups with bar=tabs, saw {len(tab_registers)}: {tab_registers}'
    )
    for item_id, side in (
        ('tab-actions-count', 'tabs'),
        ('tab-actions-options', 'tabs'),
        ('tab-actions-nowhere', 'nowhere'),
    ):
        found = matching_groups(
            'item-register', extension='layout_tour', id=item_id, bar='tabs', side=side
        )
        assert len(found) == 1, (
            f'Expected one item-register for {item_id} bar=tabs side={side}, saw {found}'
        )
        assert not lines_in(found[0]['id'], level='ERROR'), (
            f'Unexpected ERROR line inside item-register for {item_id}'
        )

    if case_slug == 'layout':
        return

    if case_slug == 'count':
        clicks = matching_groups('item-click', extension='layout_tour', id='tab-actions-count')
        assert len(clicks) == 2, f'Expected two item-click groups for Count, saw {len(clicks)}'
        for click in clicks:
            assert lines_in(
                click['id'],
                level='DEBUG',
                message='dispatching',
                action='layout_tour::CountTabAction',
            ), f'Expected dispatching CountTabAction inside item-click {click}'
        counted = [
            l.get('fields', {}).get('count')
            for l in lines
            if l.get('level') == 'DEBUG' and l.get('message') == 'counted'
        ]
        assert counted == [1, 2], f'Expected counted debug lines [1, 2], saw {counted}'
        return

    if case_slug == 'popup':
        opens = matching_groups(
            'item-popup', extension='layout_tour', id='tab-actions-options', open=True
        )
        assert len(opens) == 1 and lines_in(opens[0]['id'], level='DEBUG', message='opened'), (
            f'Expected one opened item-popup for Options, saw {opens}'
        )
        updates = matching_groups('item-update', extension='layout_tour', id='tab-actions-count')
        assert any(
            lines_in(u['id'], level='DEBUG', message='visibility changed', hidden=True)
            for u in updates
        ), f'Expected item-update hiding tab-actions-count, saw {updates}'
        closes = matching_groups(
            'item-popup', extension='layout_tour', id='tab-actions-options', open=False
        )
        assert any(
            lines_in(c['id'], level='DEBUG', message='closed', reason='escape')
            for c in closes
        ), f'Expected item-popup closed with reason=escape, saw {closes}'
        return

    if case_slug == 'keys':
        clicks = matching_groups('item-click', extension='layout_tour', id='tab-actions-count')
        assert len(clicks) == 1, f'Expected one item-click for Enter on Count, saw {len(clicks)}'
        assert lines_in(
            clicks[0]['id'],
            level='DEBUG',
            message='dispatching',
            action='layout_tour::CountTabAction',
        ), 'Expected CountTabAction dispatch on Enter'
        opens = matching_groups(
            'item-popup', extension='layout_tour', id='tab-actions-options', open=True
        )
        assert len(opens) == 1 and lines_in(opens[0]['id'], level='DEBUG', message='opened'), (
            f'Expected Space on Options to open popup, saw {opens}'
        )
        return

    if case_slug == 'narrow':
        return

    if case_slug == 'drop':
        clicks = matching_groups('item-click')
        assert not clicks, f'Dropping a tab onto Count must not trigger item-click: {clicks}'
        moves = [
            g for g in groups
            if g.get('name') == 'layout-op'
            and g.get('fields', {}).get('op') == 'move'
            and g.get('fields', {}).get('extension') == 'yard'
        ]
        moved_nodes = [g.get('fields', {}).get('node') for g in moves]
        assert moved_nodes == ['a', 'b'], (
            f'Expected shell move ops for [a, b], saw {moved_nodes}'
        )
        for move, expected_node in zip(moves, ('a', 'b')):
            assert lines_in(
                move['id'],
                level='DEBUG',
                message='node moved',
                node=expected_node,
                parent='tabs',
                slot='children',
                index=2,
            ), f'Expected node moved {expected_node} to tabs.children index=2 inside {move}'
        return

    raise AssertionError(f'Unknown tabs-trailing-actions case slug {case_slug!r}')


def main():
    cmd = sys.argv[1]
    if cmd == 'tree':
        rows = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
        phase = sys.argv[3]
        check_tree(rows, phase)
        print(f'Verified tabs-trailing-actions tree phase={phase} ({len(rows)} nodes).')
    elif cmd == 'popup-pixels':
        before_png, after_png, tree_json = sys.argv[2], sys.argv[3], sys.argv[4]
        ox = int(sys.argv[5]) if len(sys.argv) > 5 else 0
        oy = int(sys.argv[6]) if len(sys.argv) > 6 else 0
        rows = json.loads(Path(tree_json).read_text(encoding='utf-8-sig'))
        info = check_popup_pixels(before_png, after_png, rows, ox, oy)
        print(
            f'Verified popup pixel placement: top={info["detected_top"]} (item bottom={info["options_bottom"]}), '
            f'right={info["detected_right"]} (item right={info["options_right"]}).'
        )
    elif cmd == 'narrow-target':
        rows = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
        print(json.dumps(narrow_target(rows)))
    elif cmd == 'narrow':
        wide = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
        narrow = json.loads(Path(sys.argv[3]).read_text(encoding='utf-8-sig'))
        check_narrow(wide, narrow)
        print(f'Verified tabs-trailing-actions narrow layout ({len(narrow)} nodes).')
    elif cmd == 'zoom-tab':
        rows = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
        x, y = safe_tab_grab_point(rows, one(rows, 'c', TABS))
        print(json.dumps(dict(x=x, y=y)))
    elif cmd == 'drop-plan':
        rows = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
        step = int(sys.argv[3])
        print(json.dumps(drop_plan(rows, step)))
    elif cmd == 'trace':
        os_name = sys.argv[4] if len(sys.argv) > 4 else None
        trace_check(sys.argv[2], sys.argv[3], os_name=os_name)
        print(f'Verified tabs-trailing-actions trace for {sys.argv[3]}.')
    else:
        raise SystemExit(f'Unknown command {cmd!r}')


if __name__ == '__main__':
    main()
