"""AT-SPI snapshot, keyboard/pointer driver, and verification for #83 list-row-controls."""

import sys as _atspi_sys
from pathlib import Path as _AtspiPath
_atspi_sys.path.insert(0, str(_AtspiPath(__file__).resolve().parents[2] / 'scripts'))
from atspi_walk import skip_stale_node

import json
from pathlib import Path
import subprocess
import sys
import time
import gi

gi.require_version('Atspi', '2.0')
from gi.repository import Atspi, GLib

from checks import (
    LIST_ITEMS,
    LIST_NAME,
    LISTS,
    ROW0_NAME,
    check_tree,
    focused_nodes,
    option2_target,
    remove_plan,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text


def command(*args):
    return subprocess.check_output(args, text=True, timeout=8).strip()


def window_box(pid):
    wids = [
        line.strip()
        for line in command('xdotool', 'search', '--onlyvisible', '--pid', str(pid)).splitlines()
        if line.strip().isdigit()
    ]
    boxes = []
    for wid in wids:
        vals = {}
        try:
            for line in command('xwininfo', '-id', wid).splitlines():
                s = line.strip()
                if s.startswith('Absolute upper-left X:'):
                    vals['x'] = int(s.split(':', 1)[1].strip())
                elif s.startswith('Absolute upper-left Y:'):
                    vals['y'] = int(s.split(':', 1)[1].strip())
                elif s.startswith('Width:'):
                    vals['w'] = int(s.split(':', 1)[1].strip())
                elif s.startswith('Height:'):
                    vals['h'] = int(s.split(':', 1)[1].strip())
        except (ValueError, subprocess.SubprocessError):
            vals = {}
        if len(vals) != 4:
            geometry = dict(
                line.split('=', 1)
                for line in command('xdotool', 'getwindowgeometry', '--shell', wid).splitlines()
                if '=' in line
            )
            vals = dict(
                x=int(geometry['X']),
                y=int(geometry['Y']),
                w=int(geometry['WIDTH']),
                h=int(geometry['HEIGHT']),
            )
        if vals['w'] > 50 and vals['h'] > 50:
            boxes.append((wid, vals['x'], vals['y'], vals['w'], vals['h']))
    assert boxes, 'No visible YARD window'
    return max(boxes, key=lambda item: item[3] * item[4])


def parse_attr_int(attrs, key):
    val = attrs.get(key)
    if val is None:
        return None
    s = str(val).strip()
    return int(s) if s.isdigit() else None


def snapshot(pid):
    rows = []

    @skip_stale_node
    def walk(node, parent):
        state = node.get_state_set()
        role = node.get_role_name() or ''
        content = read_atspi_text(node, Atspi)
        component = node.get_component_iface()
        b = component.get_extents(Atspi.CoordType.WINDOW) if component else None
        action_iface = node.get_action_iface()
        n_actions = 0
        if action_iface is not None:
            try:
                n_actions = int(action_iface.get_n_actions())
            except GLib.Error:
                n_actions = 0
        attrs = {}
        try:
            attrs = node.get_attributes() or {}
        except GLib.Error:
            attrs = {}
        row = dict(
            id=len(rows),
            parent=parent,
            name=node.get_name() or '',
            description=node.get_description() or '',
            role=role,
            aria_role='',
            focused=state.contains(Atspi.StateType.FOCUSED),
            selected=state.contains(Atspi.StateType.SELECTED),
            checked=state.contains(Atspi.StateType.CHECKED),
            pressed=state.contains(Atspi.StateType.PRESSED),
            toggle_state=None,
            enabled=state.contains(Atspi.StateType.ENABLED),
            sensitive=state.contains(Atspi.StateType.SENSITIVE),
            n_actions=n_actions,
            invocable=None,
            position=parse_attr_int(attrs, 'posinset'),
            size=parse_attr_int(attrs, 'setsize'),
            text=content,
            bounds=[b.x, b.y, b.width, b.height] if b and b.width > 0 and b.height > 0 else None,
        )
        rows.append(row)
        for i in range(node.get_child_count()):
            child = node.get_child_at_index(i)
            if child is not None:
                walk(child, row['id'])

    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app and app.get_process_id() == pid:
            walk(app, None)
    return rows


def wait_for(fn, timeout=12.0, interval=0.15):
    deadline = time.monotonic() + timeout
    error = 'No native AT-SPI evidence'
    while time.monotonic() < deadline:
        try:
            return fn()
        except (AssertionError, GLib.Error, StopIteration) as exc:
            error = str(exc)
        time.sleep(interval)
    raise AssertionError(error)


def activate(pid):
    wid = window_box(pid)[0]
    command('xdotool', 'windowactivate', '--sync', wid)
    return wid


def capture_window(pid, out_path):
    wid = window_box(pid)[0]
    command('import', '-window', wid, '-depth', '8', str(out_path))


def click_point(pid, tx, ty, *, activate_first=True):
    wid, wx, wy, ww, wh = window_box(pid)
    assert 0 <= tx < ww and 0 <= ty < wh, (
        f'Pointer target ({tx},{ty}) outside window {ww}x{wh}'
    )
    if activate_first:
        command('xdotool', 'windowactivate', '--sync', wid)
    # Never pass --sync to mousemove: xdotool hangs if the pointer is already there.
    command('xdotool', 'mousemove', str(wx + int(tx)), str(wy + int(ty)), 'click', '1')


def send_key(pid, keysym):
    activate(pid)
    command('xdotool', 'key', '--clearmodifiers', keysym)


def record_yard27(directory, buttons):
    if not buttons:
        return
    path = Path(directory) / 'known-yard-27.txt'
    existing = []
    if path.is_file():
        for name in ('Send', 'Reject'):
            if name in path.read_text(encoding='utf-8'):
                existing.append(name)
    merged = list(dict.fromkeys([*existing, *buttons]))
    path.write_text(
        'YARD#27: disabled button(s) ' + ', '.join(merged)
        + ' retained Enabled|Sensitive in AT-SPI while Action::Click was removed (n_actions=0).\n',
        encoding='utf-8',
    )


def observe(pid, directory, phase, shot_name=None):
    directory = Path(directory)
    stem = shot_name or phase

    def check_once():
        rows = snapshot(pid)
        out = directory / f'{stem}-atspi.json'
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        info = check_tree(rows, phase)
        return rows, info

    rows, info = wait_for(check_once)
    record_yard27(directory, info.get('yard27_buttons'))
    capture_window(pid, directory / f'{stem}.png')
    focused = [(n.get('role'), n.get('name')) for n in focused_nodes(rows)]
    print(f'AT-SPI verified phase={phase} ({len(rows)} nodes, focused={focused}).', flush=True)
    return rows


def focus_signature(rows):
    return tuple(
        (n.get('role'), n.get('name'), tuple(n.get('bounds') or ()))
        for n in focused_nodes(rows)
    )


def is_list_row0_focused(rows):
    lists = [r for r in rows if r.get('role') in LISTS and r.get('name') == LIST_NAME]
    if len(lists) != 1:
        return False
    list_id = lists[0]['id']
    row0s = [
        r for r in rows
        if r.get('parent') == list_id and r.get('role') in LIST_ITEMS and r.get('name') == ROW0_NAME
    ]
    if len(row0s) != 1:
        return False
    focused = focused_nodes(rows)
    return len(focused) == 1 and focused[0]['id'] == row0s[0]['id']


def focus_list_row0(pid):
    activate(pid)
    rows = snapshot(pid)
    if is_list_row0_focused(rows):
        print('List active row (Row 0) already focused.', flush=True)
        return
    for step in range(24):
        before = focus_signature(rows)
        command('xdotool', 'key', '--clearmodifiers', 'Tab')

        def moved():
            cur = snapshot(pid)
            if is_list_row0_focused(cur) or focus_signature(cur) != before:
                return cur
            raise AssertionError(f'Focus did not advance on Tab step {step + 1}')

        try:
            rows = wait_for(moved, timeout=1.5, interval=0.06)
        except AssertionError:
            rows = snapshot(pid)
        if is_list_row0_focused(rows):
            print(f'Focused list on Row 0 via keyboard Tab ({step + 1} presses).', flush=True)
            return
        cur_names = [(n.get('role'), n.get('name')) for n in focused_nodes(rows)]
        if any(role == 'radio button' and name == 'Option 1' for role, name in cur_names):
            raise AssertionError(
                'Tab overshot the VirtualList into Row 0 Option 1 before stopping on Row 0'
            )
    raise AssertionError(
        f'Could not reach VirtualList Row 0 via Tab; last focused={focus_signature(rows)}'
    )


def click_option2(pid, tree_json):
    rows = json.loads(Path(tree_json).read_text(encoding='utf-8-sig'))
    plan = option2_target(rows)
    print(plan['detail'], flush=True)
    click_point(pid, plan['x'], plan['y'])


def trigger_remove_and_refocus(pid, approve_json):
    rows = json.loads(Path(approve_json).read_text(encoding='utf-8-sig'))
    plan = remove_plan(rows)
    wid, wx, wy, ww, wh = window_box(pid)
    for label, tx, ty in (
        ('remove button', plan['remove_x'], plan['remove_y']),
        ('Row 0 Approve', plan['approve_x'], plan['approve_y']),
    ):
        assert 0 <= tx < ww and 0 <= ty < wh, (
            f'Target {label} ({tx},{ty}) outside window {ww}x{wh}'
        )
    print(plan['detail'], flush=True)
    command('xdotool', 'windowactivate', '--sync', wid)
    # Click "Remove active row in 2 s", then click Row 0 Approve immediately well within 2 s.
    command(
        'xdotool',
        'mousemove',
        str(wx + int(plan['remove_x'])),
        str(wy + int(plan['remove_y'])),
        'click',
        '1',
    )
    time.sleep(0.12)
    command(
        'xdotool',
        'mousemove',
        str(wx + int(plan['approve_x'])),
        str(wy + int(plan['approve_y'])),
        'click',
        '1',
    )


def main():
    Atspi.init()
    op = sys.argv[1]
    pid = int(sys.argv[2])
    if op == 'observe':
        directory, phase = sys.argv[3], sys.argv[4]
        shot_name = sys.argv[5] if len(sys.argv) > 5 else None
        observe(pid, directory, phase, shot_name)
    elif op == 'focus-list':
        focus_list_row0(pid)
    elif op == 'key':
        send_key(pid, sys.argv[3])
    elif op == 'click-option2':
        click_option2(pid, sys.argv[3])
    elif op == 'remove-and-refocus':
        trigger_remove_and_refocus(pid, sys.argv[3])
    else:
        raise SystemExit(f'Unknown op {op!r}')


if __name__ == '__main__':
    main()
