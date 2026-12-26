"""AT-SPI snapshot, pointer/keyboard interaction, and verification for #82 tabs-trailing-actions."""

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
    BUTTONS,
    TAB_A,
    TABS,
    check_narrow,
    check_popup_pixels,
    check_tree,
    drop_plan,
    narrow_target,
    one,
    safe_tab_grab_point,
    valid_bounds,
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


def snapshot(pid, native=None):
    rows = []

    @skip_stale_node
    def walk(node, parent):
        state = node.get_state_set()
        content = read_atspi_text(node, Atspi)
        component = node.get_component_iface()
        b = component.get_extents(Atspi.CoordType.WINDOW) if component else None
        row = dict(
            id=len(rows),
            parent=parent,
            name=node.get_name() or '',
            description=node.get_description() or '',
            role=node.get_role_name(),
            focused=state.contains(Atspi.StateType.FOCUSED),
            selected=state.contains(Atspi.StateType.SELECTED),
            expanded=state.contains(Atspi.StateType.EXPANDED),
            text=content,
            value=content if node.get_role_name() in ('entry', 'text') else '',
            bounds=[b.x, b.y, b.width, b.height] if b and b.width > 0 and b.height > 0 else None,
        )
        rows.append(row)
        if native is not None:
            native.append(node)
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


def wait_for(fn, timeout=12.0):
    deadline = time.monotonic() + timeout
    error = 'No native AT-SPI evidence'
    while time.monotonic() < deadline:
        try:
            return fn()
        except (AssertionError, GLib.Error, StopIteration) as exc:
            error = str(exc)
        time.sleep(0.15)
    raise AssertionError(error)


def activate(pid):
    wid = window_box(pid)[0]
    command('xdotool', 'windowactivate', '--sync', wid)
    return wid


def capture_window(pid, out_path):
    wid = window_box(pid)[0]
    command('import', '-window', wid, '-depth', '8', str(out_path))


def click_node(pid, node):
    bounds = valid_bounds(node)
    assert bounds, f'No valid bounds for node {node}'
    x, y, w, h = bounds
    click_point(pid, int(x + w / 2), int(y + h / 2))


def click_point(pid, tx, ty):
    wid, wx, wy, ww, wh = window_box(pid)
    assert 0 <= tx < ww and 0 <= ty < wh, f'Pointer target outside window: ({tx}, {ty}) vs {ww}x{wh}'
    command('xdotool', 'windowactivate', '--sync', wid)
    command('xdotool', 'mousemove', str(wx + tx), str(wy + ty), 'click', '1')


def send_key(pid, keysym):
    activate(pid)
    command('xdotool', 'key', '--clearmodifiers', keysym)


def observe(pid, directory, phase, shot_name=None):
    directory = Path(directory)

    def check_once():
        rows = snapshot(pid)
        out = directory / f'{phase}-atspi.json'
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        check_tree(rows, phase)
        return rows

    rows = wait_for(check_once)
    capture_window(pid, directory / f'{shot_name or phase}.png')
    print(f'AT-SPI verified phase={phase} ({len(rows)} nodes).', flush=True)
    return rows


def invoke_zoom_out(pid):
    native = []
    button = one(snapshot(pid, native), 'Zoom Out', BUTTONS)
    action = native[button['id']].get_action_iface()
    assert action and action.get_n_actions() > 0, 'Zoom Out lacks an AT-SPI action'
    if not action.do_action(0):
        raise AssertionError('AT-SPI refused Zoom Out')


def zoom_card(pid, directory):
    rows = observe(pid, directory, 'zoom-initial')
    x, y = safe_tab_grab_point(rows, one(rows, 'c', TABS))
    click_point(pid, x, y)
    observe(pid, directory, 'zoom-selected')
    # Focus the leaf below the tab strip before dispatching ToggleZoom.
    click_point(pid, x, window_box(pid)[4] // 2)
    send_key(pid, 'shift+Escape')
    observe(pid, directory, 'zoom-card')
    invoke_zoom_out(pid)
    observe(pid, directory, 'zoom-restored')


def focus_tab_a(pid):
    activate(pid)
    for _ in range(16):
        rows = snapshot(pid)
        matches = [r for r in rows if r.get('name') == TAB_A and r.get('role') in TABS]
        if len(matches) == 1 and matches[0].get('focused') is True:
            print(f'Focused {TAB_A!r} via keyboard Tab.', flush=True)
            return
        send_key(pid, 'Tab')
        try:
            wait_for(
                lambda: _require_tab_focused(pid, TAB_A),
                timeout=0.45,
            )
            print(f'Focused {TAB_A!r} via keyboard Tab.', flush=True)
            return
        except AssertionError:
            continue
    raise AssertionError(f'Could not reach {TAB_A!r} with Tab')


def _require_tab_focused(pid, name):
    node = one(snapshot(pid), name, TABS)
    assert node.get('focused') is True, f'{name!r} not focused yet'
    return node


def narrow_window(pid, directory, wide_json):
    directory = Path(directory)
    wide_rows = json.loads(Path(wide_json).read_text(encoding='utf-8-sig'))
    plan = narrow_target(wide_rows)
    wid, _, _, _, wh = window_box(pid)
    command('xdotool', 'windowactivate', '--sync', wid)
    command('xdotool', 'windowsize', '--sync', wid, str(plan['target_w']), str(wh))

    def check_once():
        rows = snapshot(pid)
        out = directory / 'narrow-atspi.json'
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        check_narrow(wide_rows, rows)
        return rows

    rows = wait_for(check_once, timeout=12.0)
    capture_window(pid, directory / 'narrow.png')
    print(
        f'AT-SPI verified narrow layout target_w={plan["target_w"]} ({len(rows)} nodes).',
        flush=True,
    )


def drag_step(pid, tree_json, step):
    rows = json.loads(Path(tree_json).read_text(encoding='utf-8-sig'))
    plan = drop_plan(rows, int(step))
    wid, wx, wy, ww, wh = window_box(pid)
    for label, x, y in (
        ('start', plan['from_x'], plan['from_y']),
        ('target', plan['to_x'], plan['to_y']),
    ):
        assert 0 <= x < ww and 0 <= y < wh, f'Drag {label} ({x},{y}) outside window {ww}x{wh}'
    sx0, sy0 = wx + int(plan['from_x']), wy + int(plan['from_y'])
    sx1, sy1 = wx + int(plan['to_x']), wy + int(plan['to_y'])
    print(plan['detail'], flush=True)
    command('xdotool', 'windowactivate', '--sync', wid)
    command('xdotool', 'mousemove', str(sx0), str(sy0))
    time.sleep(0.1)
    command('xdotool', 'mousedown', '1')
    try:
        for i in range(1, 13):
            cx = sx0 + (sx1 - sx0) * i // 12
            cy = sy0 + (sy1 - sy0) * i // 12
            command('xdotool', 'mousemove', str(cx), str(cy))
            time.sleep(0.04)
        time.sleep(0.15)
    finally:
        command('xdotool', 'mouseup', '1')


def main():
    Atspi.init()
    op = sys.argv[1]
    if op == 'popup-pixels':
        before_png, after_png, tree_json = sys.argv[2], sys.argv[3], sys.argv[4]
        rows = json.loads(Path(tree_json).read_text(encoding='utf-8-sig'))
        info = check_popup_pixels(before_png, after_png, rows, 0, 0)
        print(
            f'Popup pixel check passed: top={info["detected_top"]} (item bottom={info["options_bottom"]}), '
            f'right={info["detected_right"]} (item right={info["options_right"]}).',
            flush=True,
        )
        return

    pid = int(sys.argv[2])
    if op == 'observe':
        directory, phase = sys.argv[3], sys.argv[4]
        shot_name = sys.argv[5] if len(sys.argv) > 5 else None
        observe(pid, directory, phase, shot_name)
    elif op == 'zoom-card':
        zoom_card(pid, sys.argv[3])
    elif op == 'click-button':
        name = sys.argv[3]
        btn = wait_for(lambda: one(snapshot(pid), name, BUTTONS))
        click_node(pid, btn)
        print(f'Clicked button {name!r}.', flush=True)
    elif op == 'focus-tab-a':
        focus_tab_a(pid)
    elif op == 'key':
        send_key(pid, sys.argv[3])
    elif op == 'narrow':
        narrow_window(pid, sys.argv[3], sys.argv[4])
    elif op == 'drag-step':
        drag_step(pid, sys.argv[3], sys.argv[4])
    else:
        raise SystemExit(f'Unknown op {op!r}')


if __name__ == '__main__':
    main()
