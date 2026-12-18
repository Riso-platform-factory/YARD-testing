"""Read AT-SPI; interact only with real keys and pointer inside YARD."""
import json
from pathlib import Path
import subprocess
import sys
import time
import gi
gi.require_version('Atspi', '2.0')
from gi.repository import Atspi, GLib
from checks import CATALOG, KEYS, OPTIONS, check, one, dim_check
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text, display_text



def command(*args):
    subprocess.run(args, check=True, timeout=8)


def output_of(*args):
    return subprocess.check_output(args, text=True, timeout=8).strip()


def window_box(pid):
    wids = [line.strip() for line in output_of('xdotool', 'search', '--onlyvisible', '--pid', str(pid)).splitlines() if line.strip().isdigit()]
    boxes = []
    for wid in wids:
        vals = {}
        try:
            for line in output_of('xwininfo', '-id', wid).splitlines():
                s = line.strip()
                if s.startswith('Absolute upper-left X:'): vals['x'] = int(s.split(':', 1)[1].strip())
                elif s.startswith('Absolute upper-left Y:'): vals['y'] = int(s.split(':', 1)[1].strip())
                elif s.startswith('Width:'): vals['w'] = int(s.split(':', 1)[1].strip())
                elif s.startswith('Height:'): vals['h'] = int(s.split(':', 1)[1].strip())
        except (ValueError, subprocess.SubprocessError):
            vals = {}
        if len(vals) != 4:
            geometry = dict(line.split('=', 1) for line in output_of('xdotool', 'getwindowgeometry', '--shell', wid).splitlines() if '=' in line)
            vals = dict(x=int(geometry['X']), y=int(geometry['Y']), w=int(geometry['WIDTH']), h=int(geometry['HEIGHT']))
        if vals['w'] > 50 and vals['h'] > 50:
            boxes.append((wid, vals['x'], vals['y'], vals['w'], vals['h']))
    assert boxes, 'No visible YARD window'
    return max(boxes, key=lambda item: item[3] * item[4])


def snapshot(pid):
    rows = []
    def walk(node, parent):
        state = node.get_state_set()
        content = read_atspi_text(node, Atspi)
        component = node.get_component_iface()
        b = component.get_extents(Atspi.CoordType.WINDOW) if component else None
        expandable = state.contains(Atspi.StateType.EXPANDABLE)
        row = dict(id=len(rows), parent=parent, name=node.get_name() or '', role=node.get_role_name(),
                   focused=state.contains(Atspi.StateType.FOCUSED), selected=state.contains(Atspi.StateType.SELECTED),
                   expanded=state.contains(Atspi.StateType.EXPANDED) if expandable else None,
                   text=content, value=content if node.get_role_name() in ('entry','text') else '',
                   bounds=[b.x, b.y, b.width, b.height] if b else None)
        rows.append(row)
        for i in range(node.get_child_count()):
            child = node.get_child_at_index(i)
            if child is not None: walk(child, row['id'])
    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app and app.get_process_id() == pid: walk(app, None)
    return rows


def run(pid, directory, case, locale):
    Atspi.init()
    c = CATALOG[locale]
    directory = Path(directory)
    seq = 0
    def observe(phase, page='general'):
        nonlocal seq
        deadline = time.monotonic() + 10
        error = 'No native tree'
        while time.monotonic() < deadline:
            try:
                rows = snapshot(pid)
                path = directory / f'{locale}-{seq}-{phase}-{page}-atspi.json'
                path.write_text(json.dumps(rows, ensure_ascii=False, indent=2))
                check(rows, phase, locale, page)
                seq += 1
                return rows
            except (AssertionError, GLib.Error) as caught: error = str(caught)
            time.sleep(.15)
        raise AssertionError(error)
    def key(*keys): command('xdotool', 'key', '--clearmodifiers', *keys)
    def click(name, roles, rows):
        node = one(rows, name, roles)
        x,y,w,h = node['bounds']
        _,wx,wy,ww,wh = window_box(pid)
        assert w > 0 and h > 0 and 0 <= x+w/2 < ww and 0 <= y+h/2 < wh, 'Pointer target outside YARD'
        command('xdotool', 'mousemove', str(wx+int(x+w/2)), str(wy+int(y+h/2)), 'click', '1')
    def shot(name): command('import', '-window', 'root', str(directory / (locale+'-'+name+'.png')))
    def network_crop(rows, name):
        x,y,w,h = one(rows, 'Network', OPTIONS)['bounds']
        wid = window_box(pid)[0]
        # Exclude the icon and row border, retaining the label only.
        command('import', '-window', wid, '-crop', f'{max(1,w-48)}x{max(1,h-8)}+{x+40}+{y+4}', str(directory / (name+'.png')))
    rows = observe('page')
    shot('general')
    if case.endswith('keyboard-a11y'):
        click(c['pages'][0], OPTIONS, rows)
        observe('keyboard')
        for page in KEYS[1:]:
            key('Down')
            observe('keyboard', page)
        for page in reversed(KEYS[:-1]):
            key('Up')
            observe('keyboard', page)
        key('Down', 'Return')
        observe('keyboard', 'appearance')
        key('Tab')
        observe('tab', 'appearance')
        shot('keyboard')
    else:
        click(c['pages'][1], OPTIONS, rows)
        rows = observe('collapsed' if case.endswith('advanced') else 'page', 'appearance')
        shot('appearance')
        if case.endswith('advanced'):
            # Tab through page controls to the Advanced button, then use Enter.
            for _ in range(40):
                if any(r['name'] == c['advanced'] and r['focused'] for r in snapshot(pid)): break
                key('Tab')
                time.sleep(.08)
            else: raise AssertionError('Advanced not keyboard reachable')
            key('Return')
            rows = observe('expanded', 'appearance')
            shot('expanded')
            click(c['advanced'], ('push button',), rows)
            observe('collapsed', 'appearance')
            shot('collapsed')
        elif case.endswith(('search', 'trace')):
            network_crop(rows, 'network-before')
            click(c['search'], ('entry', 'text'), rows)
            command('xdotool', 'type', '--clearmodifiers', 'system')
            rows = observe('search', 'appearance')
            shot('search')
            network_crop(rows, 'network-dimmed')
            dim_check(directory/'network-before.png', directory/'network-dimmed.png')
            key('ctrl+a')
            command('xdotool', 'type', '--clearmodifiers', 's44-nomatch-7291')
            rows = observe('empty', 'appearance')
            shot('empty')
            key('ctrl+a', 'BackSpace')
            rows = observe('page', 'appearance')
            shot('cleared')
            if case.endswith('trace'):
                # Refuse a private draft: confirm the draft before Return (numeric parse errors revert to published text).
                click('Ui font size', ('entry', 'text'), rows)
                key('ctrl+a')
                command('xdotool', 'type', '--clearmodifiers', 'S44-private-value-7291')
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    draft = one(snapshot(pid), 'Ui font size', ('entry', 'text'))
                    if draft['value'] == 'S44-private-value-7291': break
                    time.sleep(.15)
                else: raise AssertionError('Private value draft was not exercised')
                key('Return')
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    snap = snapshot(pid)
                    draft = one(snap, 'Ui font size', ('entry', 'text'))
                    if draft['value'] == '' and any(display_text(r) == 'Enter a number.' for r in snap): break
                    time.sleep(.15)
                else: raise AssertionError('Refused private font draft error was not observed')
                rows = observe('page', 'appearance')
                click('Network', OPTIONS, rows)
                observe('page', 'network')
    key('ctrl+w')


if __name__ == '__main__': run(int(sys.argv[1]), *sys.argv[2:])
