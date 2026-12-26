"""Read AT-SPI; interact only with real keys and pointer inside YARD."""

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
from checks import (BUTTONS, CATALOG, KEYS, OPTIONS, SHORTCUT, SHORTCUT_LABELS,
                    check, check_keymap, one, dim_check)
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
    @skip_stale_node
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
    blocked_exit = 0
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
    def in_window(node):
        bounds = node.get('bounds')
        if not bounds:
            return False
        x, y, w, h = bounds
        _, _, _, ww, wh = window_box(pid)
        return w > 0 and h > 0 and 0 <= x + w / 2 < ww and 0 <= y + h / 2 < wh
    def click(name, roles, rows):
        node = one(rows, name, roles)
        assert in_window(node), 'Pointer target outside YARD'
        x, y, w, h = node['bounds']
        _, wx, wy, _, _ = window_box(pid)
        command('xdotool', 'mousemove', str(wx + int(x + w / 2)), str(wy + int(y + h / 2)), 'click', '1')
    def shot(name): command('import', '-window', 'root', str(directory / (locale+'-'+name+'.png')))
    def network_crop(rows, name):
        x,y,w,h = one(rows, 'Network', OPTIONS)['bounds']
        wid = window_box(pid)[0]
        # Exclude the icon and row border, retaining the label only.
        command('import', '-window', wid, '-crop', f'{max(1,w-48)}x{max(1,h-8)}+{x+40}+{y+4}', str(directory / (name+'.png')))
    initial_page = 'appearance' if (case.endswith('keyboard-a11y') and locale == 'vi') else 'general'
    rows = observe('page', initial_page)
    shot(initial_page)
    if case.startswith('settings-groups-shortcuts'):
        change, restore, _ = SHORTCUT_LABELS[locale]
        click(c['pages'][KEYS.index('shortcuts')], OPTIONS, rows)
        rows = observe('page', 'shortcuts')
        click(c['search'], ('entry', 'text'), rows)
        command('xdotool', 'type', '--clearmodifiers', 'focus')
        observe('shortcut-list', 'shortcuts')
        shot('shortcuts')
        command('xdotool', 'type', '--clearmodifiers', 'down')
        rows = observe('shortcut-ready', 'shortcuts')
        click(change + SHORTCUT, BUTTONS, rows)
        observe('shortcut-capture', 'shortcuts')
        key('ctrl+j', 'ctrl+g', 'Return')
        rows = observe('shortcut-saved', 'shortcuts')
        check_keymap(directory, 'saved')
        shot('shortcut-saved')
        click(restore + SHORTCUT, BUTTONS, rows)
        observe('shortcut-restored', 'shortcuts')
        check_keymap(directory, 'restored')
    elif case.endswith('keyboard-a11y'):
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
            initial_button = one(rows, c['advanced'], ('push button',))
            initial_expanded = initial_button.get('expanded')
            if initial_expanded is None:
                print('Known issue YARD#85: AT-SPI Advanced exposes no Expandable/Expanded state '
                      '(https://github.com/Riso-platform-factory/YARD/issues/85); '
                      'native expanded state cannot be checked. Required field visibility and keyboard reach checks continue.',
                      flush=True)
            # Tab through page controls to the Advanced button, then use Enter.
            for _ in range(40):
                if any(r['name'] == c['advanced'] and r['role'] == 'push button' and r['focused'] for r in snapshot(pid)): break
                key('Tab')
                time.sleep(.08)
            else: raise AssertionError('Advanced not keyboard reachable')
            scroll_deadline = time.monotonic() + 1.0
            focused_button = None
            while True:
                try:
                    focused_button = one(snapshot(pid), c['advanced'], ('push button',))
                    if in_window(focused_button): break
                except (AssertionError, GLib.Error):
                    pass
                if time.monotonic() >= scroll_deadline:
                    if focused_button and focused_button['focused']:
                        raise AssertionError('Focused Advanced button not scrolled into view (settings-groups.md:70)')
                    raise AssertionError('Pointer target outside YARD')
                time.sleep(.1)
            key('Return')
            rows = observe('expanded', 'appearance')
            shot('expanded')
            expanded_button = one(rows, c['advanced'], ('push button',))
            expanded_state = expanded_button.get('expanded')
            if expanded_button['focused'] and not in_window(expanded_button):
                raise AssertionError('Focused Advanced button not scrolled into view (settings-groups.md:70)')
            click(c['advanced'], ('push button',), rows)
            rows = observe('collapsed', 'appearance')
            shot('collapsed')
            collapsed_button = one(rows, c['advanced'], ('push button',))
            collapsed_state = collapsed_button.get('expanded')
            if ((initial_expanded is not None and initial_expanded is not False)
                    or (expanded_state is not None and expanded_state is not True)
                    or (collapsed_state is not None and collapsed_state is not False)):
                raise AssertionError('Advanced expanded state wrong or unavailable')
            states = dict(initial_collapsed=initial_expanded, expanded=expanded_state, collapsed=collapsed_state)
            available = all(v is not None for v in states.values())
            result = dict(
                expandable_state_available=available,
                expanded_state_verified=available,
                observed_expanded_states=states,
                keyboard_reachable=True,
                focused_in_view=True,
                fields_verified=True,
                unavailable_states=[] if available else ['Expandable', 'Expanded'],
                known_defects=[] if available else ['YARD#85'],
            )
            (directory / f'{case}-result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
            print(f'OS observation [{case}] Keyboard reach, focused-in-view check, and Advanced field '
                  f'expand/collapse visibility matched; AT-SPI expanded state verified={available}.', flush=True)
            if not available:
                blocked_exit = 77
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
    return blocked_exit


if __name__ == '__main__': raise SystemExit(run(int(sys.argv[1]), *sys.argv[2:]))
