"""Unit tests for #82 tabs-trailing-actions native tree, pixel, narrow, drop, and trace checks."""

from contextlib import redirect_stdout
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from checks import (
    DROP1_TABS,
    DROP2_TABS,
    INITIAL_TABS,
    TAB_A,
    TAB_B,
    TAB_C,
    check_narrow,
    check_popup_pixels,
    check_tree,
    drop_plan,
    narrow_target,
    trace_check,
)

REPO = Path(__file__).resolve().parents[2]
PIN = 'b6ccf700e0e42c299bd1d0656d8c341d5d8c6cb9'


def make_roles(system):
    if system == 'linux':
        return dict(
            tablist='page tab list',
            tab='page tab',
            button='push button',
            heading='heading',
            label='label',
            status='status bar',
            window='frame',
        )
    return dict(
        tablist='ControlType.Tab',
        tab='ControlType.TabItem',
        button='ControlType.Button',
        heading='ControlType.Text',
        label='ControlType.Text',
        status='ControlType.StatusBar',
        window='ControlType.Window',
    )


def make_tree(
    system='linux',
    *,
    bar_width=1000,
    tab_names=None,
    selected=TAB_A,
    count_value=0,
    count_visible=True,
    popup=None,
    focused=None,
    nowhere=False,
    origin=(0, 0),
    count_size=(24, 24),
    options_size=(76, 24),
    gap=4,
    trailing_pad=6,
    tab_width=170,
):
    roles = make_roles(system)
    ox, oy = origin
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
            text=name if role in (roles['label'], roles['status']) else '',
            value='',
            bounds=None,
        )
        row.update(kw)
        rows.append(row)
        return row['id']

    win = add('yard', roles['window'], bounds=[ox, oy, bar_width, 640])
    tab_bar_y = oy + 32
    tab_bar_h = 32
    tab_bar = add('', roles['tablist'], win, bounds=[ox, tab_bar_y, bar_width, tab_bar_h])

    names = list(tab_names if tab_names is not None else INITIAL_TABS)
    tx = ox + 4
    for name in names:
        tid = add(
            name,
            roles['tab'],
            tab_bar,
            selected=(name == selected),
            focused=(focused == name),
            bounds=[tx, tab_bar_y + 2, tab_width, 28],
        )
        add(
            f'Close {name}',
            roles['button'],
            tid,
            bounds=[tx + tab_width - 22, tab_bar_y + 8, 16, 16],
        )
        tx += tab_width + 2

    opt_w, opt_h = options_size
    cnt_w, cnt_h = count_size
    opt_x = ox + bar_width - trailing_pad - opt_w
    opt_y = tab_bar_y + 4
    cnt_x = opt_x - gap - cnt_w
    cnt_y = tab_bar_y + 4

    if count_visible:
        add(
            'Count',
            roles['button'],
            tab_bar,
            focused=(focused == 'Count'),
            bounds=[cnt_x, cnt_y, cnt_w, cnt_h],
        )
    opt_id = add(
        'Options',
        roles['button'],
        tab_bar,
        focused=(focused == 'Options'),
        bounds=[opt_x, opt_y, opt_w, opt_h],
    )
    # Real items with text include a child Label node (same ControlType.Text as Heading on Windows).
    add('Options', roles['label'], opt_id, bounds=[opt_x + 20, opt_y + 4, 48, 16])

    if nowhere:
        add('Nowhere', roles['button'], tab_bar, bounds=[opt_x - 120, opt_y, 64, 24])

    # Card a body nodes.
    add('Tabs bar actions', roles['heading'], win, bounds=[ox + 16, oy + 80, 200, 24])
    add('Count', roles['heading'], win, bounds=[ox + 16, oy + 128, 300, 22])
    add(f'Count: {count_value}', roles['status'], win, bounds=[ox + 16, oy + 158, 120, 18])

    if popup in ('Hide Count', 'Show Count'):
        # Popup sits right under Options, right edge aligned with Options right edge.
        pop_w = 180
        pop_right = opt_x + opt_w
        pop_left = pop_right - pop_w
        pop_top = opt_y + opt_h
        pad = 17  # border_1 + Space::S16
        inner_w = pop_w - 2 * pad
        add('Options', roles['heading'], win, bounds=[pop_left + pad, pop_top + pad, 70, 20])
        add('Count item', roles['heading'], win, bounds=[pop_left + pad, pop_top + pad + 32, inner_w, 22])
        add(
            popup,
            roles['button'],
            win,
            focused=(focused == popup),
            bounds=[pop_left + pad, pop_top + pad + 66, 96, 26],
        )

    return rows


def write_png(path, width, height, pixels_rgb):
    def chunk(kind, payload):
        return (
            struct.pack('>I', len(payload))
            + kind
            + payload
            + struct.pack('>I', zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw.extend(pixels_rgb[y])
    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    data = (
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', ihdr)
        + chunk(b'IDAT', zlib.compress(bytes(raw)))
        + chunk(b'IEND', b'')
    )
    Path(path).write_bytes(data)


def paint_window_png(
    path,
    *,
    width=1000,
    height=300,
    bg=(59, 65, 77),
    popup_rect=None,
    popup_bg=(47, 52, 62),
    border=(54, 60, 70),
):
    rows = [bytearray(bg) * width for _ in range(height)]
    if popup_rect is not None:
        x0, y0, x1, y1 = popup_rect
        for y in range(max(0, y0), min(height, y1)):
            row = rows[y]
            for x in range(max(0, x0), min(width, x1)):
                color = border if (x == x0 or x == x1 - 1 or y == y0 or y == y1 - 1) else popup_bg
                row[x * 3:x * 3 + 3] = bytes(color)
    write_png(path, width, height, rows)


def base_trace_rows(case_slug):
    if case_slug == 'zoom':
        return [
            dict(kind='group-start', t=1, id=1, name='layout-tour', fields=dict(case='zoom')),
            dict(kind='group-start', t=2, id=2, name='zoom', fields=dict(node='c')),
            dict(kind='line', t=3, group=2, level='DEBUG', message='zoomed', fields=dict(node='c')),
            dict(kind='group-start', t=4, id=3, name='zoom-out', fields=dict(extension='yard')),
            dict(kind='line', t=5, group=3, level='DEBUG', message='zoomed out', fields=dict(node='c')),
            dict(kind='run-end', t=6),
        ]
    rows = [
        dict(kind='group-start', t=10, id=1, name='app-startup', fields={}),
        dict(kind='group-start', t=20, id=2, parent=1, name='layout-tour', fields=dict(case='tab-actions')),
        dict(
            kind='group-start', t=30, id=3, parent=2, name='item-register',
            fields=dict(extension='layout_tour', id='tab-actions-count', bar='tabs', side='tabs'),
        ),
        dict(kind='line', t=31, group=3, level='DEBUG', target='yard_shell::shell::items', message='registered', fields={}),
        dict(
            kind='group-start', t=40, id=4, parent=2, name='item-register',
            fields=dict(extension='layout_tour', id='tab-actions-options', bar='tabs', side='tabs'),
        ),
        dict(kind='line', t=41, group=4, level='DEBUG', target='yard_shell::shell::items', message='registered', fields={}),
        dict(
            kind='group-start', t=50, id=5, parent=2, name='item-register',
            fields=dict(extension='layout_tour', id='tab-actions-nowhere', bar='tabs', side='nowhere'),
        ),
        dict(kind='line', t=51, group=5, level='DEBUG', target='yard_shell::shell::items', message='registered', fields={}),
        dict(kind='group-start', t=60, id=6, name='window-open', fields={}),
    ]
    if case_slug == 'count':
        for i in (1, 2):
            gid = 100 + i
            rows.extend([
                dict(
                    kind='group-start', t=100 * i, id=gid, name='item-click',
                    fields=dict(extension='layout_tour', id='tab-actions-count'),
                ),
                dict(
                    kind='line', t=100 * i + 1, group=gid, level='DEBUG',
                    target='yard_shell::shell::items', message='dispatching',
                    fields=dict(action='layout_tour::CountTabAction'),
                ),
                dict(
                    kind='line', t=100 * i + 2, group=gid, level='DEBUG',
                    target='layout_tour::tab_actions', message='counted',
                    fields=dict(count=i),
                ),
            ])
    elif case_slug == 'popup':
        rows.extend([
            dict(
                kind='group-start', t=200, id=20, name='item-popup',
                fields=dict(extension='layout_tour', id='tab-actions-options', open=True),
            ),
            dict(kind='line', t=201, group=20, level='DEBUG', target='yard_shell::shell::items', message='opened', fields={}),
            dict(
                kind='group-start', t=210, id=21, name='item-update',
                fields=dict(extension='layout_tour', id='tab-actions-count'),
            ),
            dict(
                kind='line', t=211, group=21, level='DEBUG', target='yard_shell::shell::items',
                message='visibility changed', fields=dict(hidden=True),
            ),
            dict(
                kind='group-start', t=220, id=22, name='item-popup',
                fields=dict(extension='layout_tour', id='tab-actions-options', open=False),
            ),
            dict(
                kind='line', t=221, group=22, level='DEBUG', target='yard_shell::shell::items',
                message='closed', fields=dict(reason='escape'),
            ),
        ])
    elif case_slug == 'keys':
        rows.extend([
            dict(
                kind='group-start', t=200, id=30, name='item-click',
                fields=dict(extension='layout_tour', id='tab-actions-count'),
            ),
            dict(
                kind='line', t=201, group=30, level='DEBUG', target='yard_shell::shell::items',
                message='dispatching', fields=dict(action='layout_tour::CountTabAction'),
            ),
            dict(
                kind='group-start', t=210, id=31, name='item-popup',
                fields=dict(extension='layout_tour', id='tab-actions-options', open=True),
            ),
            dict(kind='line', t=211, group=31, level='DEBUG', target='yard_shell::shell::items', message='opened', fields={}),
        ])
    elif case_slug == 'drop':
        for idx, node in enumerate(('a', 'b'), start=1):
            gid = 40 + idx
            rows.extend([
                dict(
                    kind='group-start', t=300 + idx * 10, id=gid, name='layout-op',
                    fields=dict(op='move', node=node, extension='yard'),
                ),
                dict(
                    kind='line', t=301 + idx * 10, group=gid, level='DEBUG',
                    target='yard_layout::tree', message='node moved',
                    fields=dict(node=node, parent='tabs', slot='children', index=2),
                ),
            ])
    rows.append(dict(kind='run-end', t=999))
    return rows


def write_trace_case(root, slug, rows, yard_log_extra=''):
    case_dir = root / f'tab-actions-{slug}'
    logs = case_dir / 'home/logs'
    logs.mkdir(parents=True, exist_ok=True)
    (logs / 'lifecycle.jsonl').write_text(
        ''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8'
    )
    (logs / 'yard.log').write_text(
        '2026-12-20T12:00:00+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n'
        + yard_log_extra,
        encoding='utf-8',
    )
    return case_dir


class TabsTrailingActionsTreeTests(unittest.TestCase):
    def test_zoom_requires_leaf_button_and_restored_selection(self):
        for system in ('linux', 'windows'):
            roles = make_roles(system)
            before = make_tree(system, tab_names=['b', 'c'], selected='b')
            after = make_tree(system, tab_names=['b', 'c'], selected='c')
            button = dict(id=0, name='Zoom Out', role=roles['button'], bounds=[930, 40, 24, 24])
            check_tree(before, 'zoom-initial')
            check_tree(after, 'zoom-selected')
            check_tree([button], 'zoom-card')
            check_tree(after, 'zoom-restored')
            for bad in ([], [dict(button, name='zoom out')], [dict(button, role=roles['label'])],
                        [dict(button, bounds=None)], [button, button], after + [button]):
                with self.assertRaises(AssertionError):
                    check_tree(bad, 'zoom-card')
            for bad in (before, [], after + [button]):
                with self.assertRaises(AssertionError):
                    check_tree(bad, 'zoom-restored')

    def test_all_phases_pass_for_linux_and_windows(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                origin = (0, 0) if system == 'linux' else (80, 40)
                check_tree(make_tree(system, origin=origin), 'layout')
                check_tree(make_tree(system, origin=origin, count_value=1), 'count-1')
                check_tree(make_tree(system, origin=origin, count_value=2), 'count-2')
                check_tree(make_tree(system, origin=origin, popup='Hide Count'), 'popup-open')
                check_tree(
                    make_tree(system, origin=origin, count_visible=False, popup='Show Count'),
                    'popup-hidden',
                )
                check_tree(
                    make_tree(system, origin=origin, count_visible=False, focused='Options'),
                    'popup-closed',
                )
                check_tree(make_tree(system, origin=origin, focused=TAB_A), 'keys-tab-focused')
                check_tree(make_tree(system, origin=origin, focused='Count'), 'keys-count-focused')
                check_tree(
                    make_tree(system, origin=origin, count_value=1, focused='Count'),
                    'keys-count-1',
                )
                check_tree(
                    make_tree(system, origin=origin, count_value=1, focused='Options'),
                    'keys-options-focused',
                )
                check_tree(
                    make_tree(system, origin=origin, count_value=1, popup='Hide Count'),
                    'keys-popup-open',
                )
                check_tree(make_tree(system, origin=origin, tab_names=DROP1_TABS), 'drop-1')
                check_tree(make_tree(system, origin=origin, tab_names=DROP2_TABS), 'drop-2')

    def test_layout_negative_cases_fail(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, nowhere=True), 'layout')
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, count_visible=False), 'layout')
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, tab_names=DROP1_TABS), 'layout')
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, count_value=1), 'layout')

                # Count placed after Options must fail.
                swapped = make_tree(system)
                cnt = next(r for r in swapped if r['name'] == 'Count' and r['role'] in ('push button', 'ControlType.Button'))
                opt = next(r for r in swapped if r['name'] == 'Options' and r['role'] in ('push button', 'ControlType.Button'))
                cnt['bounds'][0], opt['bounds'][0] = opt['bounds'][0] + 60, cnt['bounds'][0] - 60
                with self.assertRaises(AssertionError):
                    check_tree(swapped, 'layout')

                # Options drifting away from right end must fail.
                drifted = make_tree(system, trailing_pad=80)
                with self.assertRaises(AssertionError):
                    check_tree(drifted, 'layout')

                # Count outside tab bar height must fail.
                outside_y = make_tree(system)
                cnt = next(r for r in outside_y if r['name'] == 'Count' and r['role'] in ('push button', 'ControlType.Button'))
                cnt['bounds'][1] += 40
                with self.assertRaises(AssertionError):
                    check_tree(outside_y, 'layout')

                # Wrong accessible role for Count must fail.
                bad_role = make_tree(system)
                cnt = next(r for r in bad_role if r['name'] == 'Count' and r['role'] in ('push button', 'ControlType.Button'))
                cnt['role'] = 'label' if system == 'linux' else 'ControlType.Text'
                with self.assertRaises(AssertionError):
                    check_tree(bad_role, 'layout')

    def test_popup_and_keys_negative_cases_fail(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                # Escape without focus returning to Options must fail.
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, count_visible=False, focused=None), 'popup-closed')
                # Count still visible after Hide Count must fail.
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, count_visible=True, popup='Show Count'), 'popup-hidden')
                # Popup still reading Hide Count after Hide Count must fail.
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, count_visible=False, popup='Hide Count'), 'popup-hidden')
                # Popup shifted far left of Options right edge fails native geometry check.
                misaligned = make_tree(system, popup='Hide Count')
                sec = next(r for r in misaligned if r['name'] == 'Count item')
                sec['bounds'][0] -= 100
                with self.assertRaises(AssertionError):
                    check_tree(misaligned, 'popup-open')
                # Wrong Tab focus target fails.
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, focused='Options'), 'keys-count-focused')
                with self.assertRaises(AssertionError):
                    check_tree(make_tree(system, count_value=1, focused='Count'), 'keys-options-focused')

    def test_drop_plan_avoids_close_button_and_hits_count_and_gap(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                rows1 = make_tree(system, origin=(50, 20))
                p1 = drop_plan(rows1, 1)
                close_a = next(r for r in rows1 if r['name'] == f'Close {TAB_A}')
                count_btn = next(r for r in rows1 if r['name'] == 'Count' and r['role'] in ('push button', 'ControlType.Button'))
                self.assertLess(p1['from_x'], close_a['bounds'][0])
                self.assertEqual(p1['to_x'], count_btn['bounds'][0] + count_btn['bounds'][2] // 2)
                self.assertEqual(p1['to_y'], count_btn['bounds'][1] + count_btn['bounds'][3] // 2)

                rows2 = make_tree(system, origin=(50, 20), tab_names=DROP1_TABS)
                p2 = drop_plan(rows2, 2)
                cnt = next(r for r in rows2 if r['name'] == 'Count' and r['role'] in ('push button', 'ControlType.Button'))
                opt = next(r for r in rows2 if r['name'] == 'Options' and r['role'] in ('push button', 'ControlType.Button'))
                self.assertGreater(p2['to_x'], cnt['bounds'][0] + cnt['bounds'][2])
                self.assertLess(p2['to_x'], opt['bounds'][0])

                # Zero gap between Count and Options must fail step 2.
                no_gap = make_tree(system, tab_names=DROP1_TABS, gap=0)
                with self.assertRaises(AssertionError):
                    drop_plan(no_gap, 2)

    def test_narrow_target_and_check_narrow(self):
        for system in ('linux', 'windows'):
            with self.subTest(system=system):
                wide = make_tree(system, bar_width=1000)
                plan = narrow_target(wide)
                self.assertLess(plan['target_w'], plan['tabs_span'] + plan['items_w'])
                narrow = make_tree(system, bar_width=plan['target_w'])
                check_narrow(wide, narrow)

                # If Count shrinks when narrowed, check_narrow must fail.
                shrunk_count = make_tree(system, bar_width=plan['target_w'], count_size=(16, 24))
                with self.assertRaises(AssertionError):
                    check_narrow(wide, shrunk_count)

                # If Options shrinks when narrowed, check_narrow must fail.
                shrunk_opt = make_tree(system, bar_width=plan['target_w'], options_size=(50, 24))
                with self.assertRaises(AssertionError):
                    check_narrow(wide, shrunk_opt)

                # If Options loses its right-end trailing offset, check_narrow must fail.
                drifted = make_tree(system, bar_width=plan['target_w'], trailing_pad=20)
                with self.assertRaises(AssertionError):
                    check_narrow(wide, drifted)

                # If the window didn't narrow enough to overflow tabs, check_narrow must fail.
                still_wide = make_tree(system, bar_width=900)
                with self.assertRaises(AssertionError):
                    check_narrow(wide, still_wide)


class TabsTrailingActionsPopupPixelsTests(unittest.TestCase):
    def test_popup_pixels_detect_edges_for_dark_and_light_themes(self):
        palettes = (
            ('one-dark', (59, 65, 77), (47, 52, 62), (54, 60, 70)),
            ('one-light', (220, 220, 221), (235, 235, 236), (223, 223, 224)),
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for label, bg, pop_bg, border in palettes:
                with self.subTest(theme=label):
                    rows = make_tree('windows', origin=(100, 40), bar_width=1000, popup='Hide Count')
                    # Options right in image coords: 1000 - 6 = 994; bottom: 32 + 4 + 24 = 60.
                    before = tmp_dir / f'{label}-before.png'
                    after = tmp_dir / f'{label}-after.png'
                    paint_window_png(before, width=1000, height=300, bg=bg)
                    paint_window_png(
                        after, width=1000, height=300, bg=bg,
                        popup_rect=(814, 60, 994, 186), popup_bg=pop_bg, border=border,
                    )
                    info = check_popup_pixels(before, after, rows, origin_x=100, origin_y=40)
                    self.assertEqual(info['detected_top'], 60)
                    self.assertEqual(info['detected_right'], 994)

                    # Popup shifted left by 20px fails right-edge check.
                    shifted = tmp_dir / f'{label}-shifted.png'
                    paint_window_png(
                        shifted, width=1000, height=300, bg=bg,
                        popup_rect=(794, 60, 974, 186), popup_bg=pop_bg, border=border,
                    )
                    with self.assertRaises(AssertionError):
                        check_popup_pixels(before, shifted, rows, origin_x=100, origin_y=40)

                    # Identical before/after (no visible popup painted) must fail.
                    with self.assertRaises(AssertionError):
                        check_popup_pixels(before, before, rows, origin_x=100, origin_y=40)


class TabsTrailingActionsTraceAndManifestTests(unittest.TestCase):
    def test_trace_checks_pass_and_reject_corruptions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, RESULTS=str(root)):
                for slug in ('layout', 'count', 'popup', 'keys', 'narrow', 'drop', 'zoom'):
                    with self.subTest(slug=slug):
                        case_dir = write_trace_case(root, slug, base_trace_rows(slug))
                        trace_check(case_dir, slug, os_name='linux')
                        trace_check(case_dir, slug, os_name='windows')

                # Missing one bar=tabs item-register must fail.
                missing_reg = [r for r in base_trace_rows('layout') if r.get('id') != 5 and r.get('group') != 5]
                case_dir = write_trace_case(root, 'layout', missing_reg)
                with self.assertRaises(AssertionError):
                    trace_check(case_dir, 'layout', os_name='linux')

                # Only one item-click in count case must fail.
                one_click = [r for r in base_trace_rows('count') if r.get('id') != 102 and r.get('group') != 102]
                case_dir = write_trace_case(root, 'count', one_click)
                with self.assertRaises(AssertionError):
                    trace_check(case_dir, 'count', os_name='linux')

                # Accidental item-click during drop case must fail.
                drop_with_click = base_trace_rows('drop')
                drop_with_click.insert(
                    -1,
                    dict(
                        kind='group-start', t=305, id=99, name='item-click',
                        fields=dict(extension='layout_tour', id='tab-actions-count'),
                    ),
                )
                case_dir = write_trace_case(root, 'drop', drop_with_click)
                with self.assertRaises(AssertionError):
                    trace_check(case_dir, 'drop', os_name='windows')

                # Wrong drop order [b, a] must fail.
                wrong_drop = copy.deepcopy(base_trace_rows('drop'))
                for r in wrong_drop:
                    if r.get('name') == 'layout-op':
                        r['fields']['node'] = 'b' if r['fields']['node'] == 'a' else 'a'
                case_dir = write_trace_case(root, 'drop', wrong_drop)
                with self.assertRaises(AssertionError):
                    trace_check(case_dir, 'drop', os_name='windows')

                # Linux environment system-events WARN accepted on Linux, rejected on Windows.
                warn_rows = base_trace_rows('layout')
                warn_rows.insert(
                    -1,
                    dict(
                        kind='line', t=80, group=6, level='WARN',
                        target='yard_shell::system_events',
                        message='system events: network unavailable', fields={},
                    ),
                )
                case_dir = write_trace_case(
                    root,
                    'layout',
                    warn_rows,
                    '2026-12-20T12:00:01+00:00 WARN  [yard_shell::system_events] system events: network unavailable\n',
                )
                trace_check(case_dir, 'layout', os_name='linux')
                with self.assertRaises(AssertionError):
                    trace_check(case_dir, 'layout', os_name='windows')

    def test_zoom_trace_rejects_wrong_leaf_and_missing_restore(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, RESULTS=tmp):
            for index in (2, 4):
                events = base_trace_rows('zoom')
                events[index]['fields']['node'] = 'right'
                directory = write_trace_case(Path(tmp), 'zoom', events)
                with self.assertRaisesRegex(AssertionError, 'leaf c'):
                    trace_check(directory, 'zoom')
            events = base_trace_rows('zoom')
            del events[3:5]
            with self.assertRaisesRegex(AssertionError, 'zoom and restore'):
                trace_check(write_trace_case(Path(tmp), 'zoom', events), 'zoom')

    def test_manifest_docs_and_report_integration(self):
        manifest = json.loads((REPO / 'features/tabs-trailing-actions/feature.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['commit'], PIN)
        self.assertEqual(manifest['tour'], 'LAYOUT_TOUR')
        self.assertEqual(manifest['issues'], {'linux': 0, 'windows': 0})
        expected_cases = [
            'tab-actions-layout',
            'tab-actions-count',
            'tab-actions-popup',
            'tab-actions-keys',
            'tab-actions-narrow',
            'tab-actions-drop',
            'tab-actions-zoom',
        ]
        self.assertEqual(manifest['cases']['linux'], expected_cases)
        self.assertEqual(manifest['cases']['windows'], expected_cases)
        self.assertIn('yard_layout', manifest['lifecycle_targets'])

        sh_text = (REPO / 'features/tabs-trailing-actions/linux.sh').read_text(encoding='utf-8')
        ps_text = (REPO / 'features/tabs-trailing-actions/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('tab_actions_case() {', sh_text)
        self.assertNotIn('tab_actions_case() (', sh_text)
        self.assertIn('ctrl+shift+w', sh_text)
        self.assertIn('Close-TabActionsClean', ps_text)
        self.assertIn('[DesktopInput]::Drag', ps_text)

        readme = (REPO / 'README.md').read_text(encoding='utf-8')
        self.assertIn('`tabs-trailing-actions`', readme)
        self.assertIn('tabs-trailing-actions', (REPO / 'features.txt').read_text(encoding='utf-8').strip().split(','))
        self.assertIn(PIN, (REPO / 'features/tabs-trailing-actions/coverage.md').read_text(encoding='utf-8'))

        # Verify report.py summarizes PASS and flags corrupt trace as FAIL.
        spec = importlib.util.spec_from_file_location(
            'tabs_report', REPO / 'features/tabs-trailing-actions/report.py'
        )
        rep_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rep_mod)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for slug in ('layout', 'count', 'popup', 'keys', 'narrow', 'drop', 'zoom'):
                cdir = write_trace_case(root, slug, base_trace_rows(slug))
                (cdir / 'layout-atspi.json').write_text('[]', encoding='utf-8')
            fake_report = type(
                'FakeReport',
                (),
                {
                    'ROOT': root,
                    'read_case': staticmethod(
                        lambda name, os_name: dict(case=name, status='PASS', detail='ok', evidence=[])
                    ),
                },
            )()
            with patch.dict(os.environ, RESULTS=str(root)):
                summarized = rep_mod.rows(fake_report, manifest, 'linux')
            self.assertEqual([r['status'] for r in summarized], ['PASS'] * len(expected_cases))
            self.assertTrue(all(r['evidence'] for r in summarized))


class TabsTrailingActionsLinuxDriverTests(unittest.TestCase):
    def load_driver(self):
        atspi = SimpleNamespace(init=lambda: None)
        repository = SimpleNamespace(Atspi=atspi, GLib=SimpleNamespace(Error=RuntimeError))
        gi_mod = SimpleNamespace(require_version=lambda *_: None, repository=repository)
        with patch.dict(sys.modules, {'gi': gi_mod, 'gi.repository': repository}):
            spec = importlib.util.spec_from_file_location(
                'tabs_trailing_actions_linux_atspi',
                REPO / 'features/tabs-trailing-actions/linux-atspi.py',
            )
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        return mod

    def test_zoom_out_uses_native_action_and_fails_on_refusal(self):
        driver = self.load_driver()
        calls = []
        action = SimpleNamespace(get_n_actions=lambda: 1, do_action=lambda i: calls.append(i) or False)
        def snapshot(pid, native):
            native.append(SimpleNamespace(get_action_iface=lambda: action))
            return [dict(id=0, name='Zoom Out', role='push button')]
        with patch.object(driver, 'snapshot', snapshot), self.assertRaisesRegex(AssertionError, 'refused'):
            driver.invoke_zoom_out(123)
        self.assertEqual(calls, [0])

    def test_click_node_never_uses_mousemove_sync(self):
        driver = self.load_driver()
        rows = make_tree('linux', bar_width=1000)
        count_btn = next(r for r in rows if r['name'] == 'Count' and r['role'] == 'push button')
        bx, by, bw, bh = count_btn['bounds']
        wx, wy = 100, 20
        expected_x = str(wx + int(bx + bw / 2))
        expected_y = str(wy + int(by + bh / 2))
        calls = []

        with patch.object(driver, 'window_box', return_value=('42', wx, wy, 1000, 640)), \
             patch.object(driver, 'command', side_effect=lambda *args: calls.append(args)):
            driver.click_node(123, count_btn)
            driver.click_node(123, count_btn)

        expected_click = [
            ('xdotool', 'windowactivate', '--sync', '42'),
            ('xdotool', 'mousemove', expected_x, expected_y, 'click', '1'),
        ]
        self.assertEqual(calls, expected_click + expected_click)
        for cmd in calls:
            if cmd[:2] == ('xdotool', 'mousemove'):
                self.assertNotIn('--sync', cmd)

    def test_drag_step_never_uses_mousemove_sync(self):
        driver = self.load_driver()
        rows = make_tree('linux', bar_width=1000)
        plan = drop_plan(rows, 1)
        wx, wy = 100, 20
        calls = []

        with tempfile.TemporaryDirectory() as tmp:
            tree_path = Path(tmp) / 'layout-atspi.json'
            tree_path.write_text(json.dumps(rows), encoding='utf-8')
            with redirect_stdout(io.StringIO()), \
                 patch.object(driver, 'window_box', return_value=('42', wx, wy, 1000, 640)), \
                 patch.object(driver, 'command', side_effect=lambda *args: calls.append(args)), \
                 patch.object(driver.time, 'sleep'):
                driver.drag_step(123, str(tree_path), 1)

        self.assertEqual(calls[0], ('xdotool', 'windowactivate', '--sync', '42'))
        self.assertEqual(
            calls[1],
            ('xdotool', 'mousemove', str(wx + int(plan['from_x'])), str(wy + int(plan['from_y']))),
        )
        self.assertEqual(calls[2], ('xdotool', 'mousedown', '1'))
        self.assertEqual(calls[-1], ('xdotool', 'mouseup', '1'))
        moves = [cmd for cmd in calls if cmd[:2] == ('xdotool', 'mousemove')]
        self.assertEqual(len(moves), 13)
        self.assertEqual(
            moves[-1],
            ('xdotool', 'mousemove', str(wx + int(plan['to_x'])), str(wy + int(plan['to_y']))),
        )
        for cmd in moves:
            self.assertNotIn('--sync', cmd)


if __name__ == '__main__':
    unittest.main()
