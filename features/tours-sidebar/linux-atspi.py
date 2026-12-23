"""AT-SPI snapshot, pointer/keyboard interaction, and verification for tours-sidebar."""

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

from checks import BUTTONS, ENTRIES, ITEMS, STRINGS, TOUR_TITLE, check_tree, one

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


def snapshot(pid):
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
            pressed=state.contains(Atspi.StateType.PRESSED),
            checked=state.contains(Atspi.StateType.CHECKED),
            text=content,
            value=content if node.get_role_name() in ('entry', 'text') else '',
            bounds=[b.x, b.y, b.width, b.height] if b else None,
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


def click_node(pid, node):
    bounds = node.get('bounds')
    assert bounds and bounds[2] > 0 and bounds[3] > 0, f'No bounds for node {node}'
    x, y, w, h = bounds
    _, wx, wy, ww, wh = window_box(pid)
    assert 0 <= x + w / 2 < ww and 0 <= y + h / 2 < wh, f'Pointer target outside window: {bounds} vs {ww}x{wh}'
    command('xdotool', 'mousemove', str(wx + int(x + w / 2)), str(wy + int(y + h / 2)), 'click', '1')


def key(value):
    command('xdotool', 'key', '--clearmodifiers', value)


def type_ascii(text):
    command('xdotool', 'type', '--delay', '25', '--clearmodifiers', '--', text)


def observe(pid, directory, phase, locale='en'):
    directory = Path(directory)

    def check_once():
        rows = snapshot(pid)
        out = directory / f'{locale}-{phase}-atspi.json'
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        check_tree(rows, phase, locale)
        return rows

    rows = wait_for(check_once)
    wid = window_box(pid)[0]
    command('import', '-window', wid, str(directory / f'{locale}-{phase}.png'))
    print(f'AT-SPI verified phase={phase} locale={locale} ({len(rows)} nodes).', flush=True)
    return rows


def filter_tour(pid, query=TOUR_TITLE):
    search = wait_for(lambda: one(snapshot(pid), STRINGS['en']['search'], ENTRIES))
    click_node(pid, search)
    key('ctrl+a')
    key('BackSpace')
    type_ascii(query)

    def verify():
        entry = one(snapshot(pid), STRINGS['en']['search'], ENTRIES)
        assert entry.get('value') == query, f'Search expected {query!r}, got {entry.get("value")!r}'
        return one(snapshot(pid), query, ITEMS)

    return wait_for(verify)


def main():
    Atspi.init()
    op = sys.argv[1]
    pid = int(sys.argv[2])
    if op == 'observe':
        directory, phase = sys.argv[3], sys.argv[4]
        locale = sys.argv[5] if len(sys.argv) > 5 else 'en'
        observe(pid, directory, phase, locale)
    elif op == 'open-row':
        row = filter_tour(pid, TOUR_TITLE)
        click_node(pid, row)
    elif op == 'close-tab':
        btn = wait_for(lambda: one(snapshot(pid), STRINGS['en']['close_tour'], BUTTONS))
        click_node(pid, btn)
    elif op == 'focus-row':
        filter_tour(pid, TOUR_TITLE)
        key('Down')
        wait_for(lambda: _require_focused_row(pid, TOUR_TITLE))
    elif op == 'enter':
        key('Return')
    else:
        raise SystemExit(f'Unknown op {op!r}')


def _require_focused_row(pid, title):
    row = one(snapshot(pid), title, ITEMS)
    assert row.get('focused') is True, f'{title!r} row not focused yet'
    return row


if __name__ == '__main__':
    main()
