"""AT-SPI snapshot, keyboard/pointer driver, and verification for #85 text-completion."""

import sys as _atspi_sys
from pathlib import Path as _AtspiPath
_atspi_sys.path.insert(0, str(_AtspiPath(__file__).resolve().parents[2] / 'scripts'))
from atspi_walk import skip_stale_node
from atspi_frame import observe_frame

import json
from pathlib import Path
import subprocess
import sys
import time
import gi

gi.require_version('Atspi', '2.0')
from gi.repository import Atspi, GLib

from checks import (
    CLOSED_MESSAGE_LINES,
    CLOSED_SEARCH_TEXT,
    DIALOG_NAME,
    MESSAGE_NAME,
    OPEN_DIALOG_NAME,
    PERSON_NAME,
    SEARCH_NAME,
    TEXT_FIELDS,
    check_ocr,
    check_popup_visual,
    check_tree,
    crop_for_ocr,
    diff_images,
    field_value,
    find_button,
    find_dialogs,
    find_field,
    valid_bounds,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text


def command(*args, timeout=10):
    return subprocess.check_output(args, text=True, timeout=timeout).strip()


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
    return int(s) if s.isdecimal() else None


def snapshot(pid, cached_box=None):
    _, _, _, ww, wh = cached_box if cached_box is not None else window_box(pid)
    rows = []
    multi_state = getattr(Atspi.StateType, 'MULTI_LINE', None)
    single_state = getattr(Atspi.StateType, 'SINGLE_LINE', None)
    expanded_state = getattr(Atspi.StateType, 'EXPANDED', None)
    ctrl_rel = getattr(Atspi.RelationType, 'CONTROLLER_FOR', None)

    @skip_stale_node
    def walk(node, parent):
        state = node.get_state_set()
        role = node.get_role_name() or ''
        text_iface = node.get_text_iface()
        content = read_atspi_text(node, Atspi)
        component = node.get_component_iface()
        b = component.get_extents(Atspi.CoordType.WINDOW) if component else None
        attrs = {}
        if role in ('list item', 'page tab'):
            try:
                attrs = node.get_attributes() or {}
            except GLib.Error:
                attrs = {}
        controller_for = None
        if role in ('entry', 'text') and ctrl_rel is not None:
            try:
                rels = node.get_relation_set() or []
                targets = []
                for rel in rels:
                    if rel.get_relation_type() == ctrl_rel:
                        for j in range(rel.get_n_targets()):
                            target = rel.get_target(j)
                            if target is not None:
                                targets.append(target.get_role_name() or '')
                controller_for = targets
            except (AttributeError, GLib.Error):
                controller_for = None
        row = dict(
            id=len(rows),
            parent=parent,
            name=node.get_name() or '',
            description=node.get_description() or '',
            role=role,
            focused=state.contains(Atspi.StateType.FOCUSED),
            selected=state.contains(Atspi.StateType.SELECTED),
            expanded=state.contains(expanded_state) if expanded_state is not None else False,
            multiline=state.contains(multi_state) if multi_state is not None else None,
            single_line=state.contains(single_state) if single_state is not None else None,
            position=parse_attr_int(attrs, 'posinset'),
            size=parse_attr_int(attrs, 'setsize'),
            controller_for=controller_for,
            has_text_iface=text_iface is not None,
            text=content,
            value=content if role in ('entry', 'text') else '',
            bounds=[b.x, b.y, b.width, b.height] if b and b.width > 0 and b.height > 0 else None,
        )
        if parent is None:
            row['client_bounds'] = [0, 0, ww, wh]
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


def wait_for(fn, timeout=12.0, interval=0.12):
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


def capture_window(pid, out_path, *, timeout=10):
    wid = window_box(pid)[0]
    command('import', '-window', wid, '-depth', '8', str(out_path), timeout=timeout)


def click_point(pid, tx, ty, *, activate_first=True):
    wid, wx, wy, ww, wh = window_box(pid)
    assert 0 <= tx < ww and 0 <= ty < wh, (
        f'Pointer target ({tx},{ty}) outside window {ww}x{wh}'
    )
    if activate_first:
        command('xdotool', 'windowactivate', '--sync', wid)
    # Never pass --sync to mousemove: xdotool hangs if the pointer is already there.
    command('xdotool', 'mousemove', str(wx + int(tx)), str(wy + int(ty)), 'click', '1')


def click_node(pid, node, *, activate_first=True):
    bounds = valid_bounds(node)
    assert bounds, f'No valid bounds for node {node}'
    click_point(
        pid,
        bounds[0] + bounds[2] // 2,
        bounds[1] + bounds[3] // 2,
        activate_first=activate_first,
    )


def click_button(pid, name):
    btn = wait_for(lambda: find_button(snapshot(pid), name))
    click_node(pid, btn)
    print(f'Clicked button {name!r} at {btn["bounds"]}.', flush=True)


def focus_field(pid, name, *, in_dialog=False):
    def locate():
        rows = snapshot(pid)
        ancestor = None
        if in_dialog:
            dialogs = find_dialogs(rows)
            assert len(dialogs) == 1, f'Expected {DIALOG_NAME!r} dialog before focusing {name!r}'
            ancestor = dialogs[0]
        return find_field(rows, name, ancestor=ancestor)

    field = wait_for(locate)
    if not field.get('focused'):
        click_node(pid, field)

    def focused():
        node = locate()
        assert node.get('focused') is True, f'{name!r} did not receive focus yet'
        return node

    wait_for(focused, timeout=6.0, interval=0.08)
    print(f'Focused text field {name!r}.', flush=True)


def send_key(pid, keysym, *, activate_first=True):
    if activate_first:
        activate(pid)
    command('xdotool', 'key', '--clearmodifiers', keysym)


def type_text(pid, text, *, delay_ms=20, activate_first=True):
    if activate_first:
        activate(pid)
    command(
        'xdotool',
        'type',
        '--delay',
        str(delay_ms),
        '--clearmodifiers',
        '--',
        text,
        timeout=max(12, int(len(text) * delay_ms / 1000.0) + 10),
    )


def frame_ocr_requirement(phase, info):
    requirements = {
        'open-at': ('popup_box', [r'Ada', r'Alan', r'Grace', r'Linus'], []),
        'open-at-a': ('popup_box', [r'Ada', r'Alan', r'Grace', r'Barbara'], [r'Linus', r'\bKen\b']),
        'pending-ready': ('popup_box', [r'release.?notes', r'login.?bug', r'design.?review', r'onboarding'], []),
        'closed-message-newline': ('message_bounds', [r'Quill', r'Vesper'], []),
        'dialog-list-open': ('popup_box', [r'Ada', r'Alan', r'Grace', r'Linus'], []),
        'dialog-list-closed': ('popup_box', [], [r'Alan', r'Grace', r'Linus']),
    }
    if phase in requirements:
        box, present, absent = requirements[phase]
        return info[box], present, absent
    return None


def observe(pid, directory, phase, *, shot_name=None, refs=None, timeout=12.0):
    directory = Path(directory)
    stem = shot_name or phase
    shot = directory / f'{stem}.png'
    deadline = time.monotonic() + timeout

    def read():
        rows = snapshot(pid)
        out = directory / f'{stem}-atspi.json'
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        return rows, check_tree(rows, phase, refs=refs)

    def validate(state, shot, remaining):
        requirement = frame_ocr_requirement(phase, state[1])
        if requirement:
            box, present, absent = requirement
            crop = directory / f'{stem}-frame-crop.png'
            crop_for_ocr(shot, crop, box)
            budget = deadline - time.monotonic()
            assert budget > 0, 'Screenshot validation used the phase deadline'
            check_ocr('tesseract', crop, present=present, absent=absent, timeout=min(3, budget))

    rows, info = observe_frame(
        read, lambda path, budget: capture_window(pid, path, timeout=min(10, budget)),
        validate, shot, deadline=deadline, phase=phase,
        retry_errors=(AssertionError, GLib.Error, StopIteration))
    print(
        f'AT-SPI verified phase={phase} status={info["status_text"]!r} '
        f'message={info["message_bounds"]}.',
        flush=True,
    )
    return rows, info, shot


def observe_pending_immediate(pid, directory, cached_box):
    """Fast-poll AT-SPI inside the 300ms lookup window with zero subprocess overhead."""
    directory = Path(directory)
    t0 = time.monotonic()
    deadline = t0 + 0.35
    last_rows = None
    while time.monotonic() < deadline:
        try:
            rows = snapshot(pid, cached_box=cached_box)
        except GLib.Error:
            time.sleep(0.015)
            continue
        last_rows = rows
        matches = [
            r for r in rows
            if r.get('name') == MESSAGE_NAME and r.get('role') in TEXT_FIELDS
        ]
        if len(matches) == 1 and field_value(matches[0]) == '#':
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            out = directory / 'pending-immediate-atspi.json'
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
            info = check_tree(rows, 'pending-immediate')
            shot = directory / 'pending-immediate.png'
            capture_window(pid, shot)
            print(
                f'AT-SPI verified phase=pending-immediate elapsed_ms={elapsed_ms} '
                f'status={info["status_text"]!r}.',
                flush=True,
            )
            return rows, info, shot
        time.sleep(0.015)
    if last_rows is not None:
        (directory / 'pending-immediate-atspi.json').write_text(
            json.dumps(last_rows, ensure_ascii=False, indent=2), encoding='utf-8'
        )
    raise AssertionError('Did not observe "#" in Message before pending timeout')


def run_case(pid, directory, slug):
    directory = Path(directory)

    if slug == 'open':
        observe(pid, directory, 'initial')
        focus_field(pid, MESSAGE_NAME)
        _, _, focused_shot = observe(pid, directory, 'message-focused', shot_name='focused')

        type_text(pid, 'Hi @', delay_ms=25, activate_first=False)
        _, open_info, open_shot = observe(pid, directory, 'open-at')
        vis = check_popup_visual(
            focused_shot,
            open_shot,
            open_info['message_bounds'],
            open_info['popup_box'],
            side=open_info['popup_side'],
            min_changed=1000,
            min_h=110,
        )
        open_crop = directory / 'open-at-popup-crop.png'
        crop_for_ocr(open_shot, open_crop, vis['bbox'])
        ocr_open = check_ocr('tesseract', open_crop, present=[r'Ada', r'Alan', r'Grace', r'Linus'])
        print(
            f'Verified open-at popup visual bbox={vis["bbox"]} changed={vis["changed"]}px ocr={ocr_open!r}',
            flush=True,
        )

        # Type 'a' without refocusing to prove Message kept keyboard focus.
        type_text(pid, 'a', delay_ms=20, activate_first=False)
        _, _, filtered_shot = observe(pid, directory, 'open-at-a')
        diff_images(open_shot, filtered_shot, min_changed=300, region=vis['bbox'])
        filtered_crop = directory / 'open-at-a-popup-crop.png'
        crop_for_ocr(filtered_shot, filtered_crop, vis['bbox'])
        ocr_filtered = check_ocr(
            'tesseract',
            filtered_crop,
            present=[r'Ada', r'Alan', r'Grace', r'Barbara'],
            absent=[r'Linus', r'\bKen\b'],
        )
        print(f'Verified open-at-a popup OCR: {ocr_filtered!r}', flush=True)
        return

    if slug == 'keys':
        observe(pid, directory, 'initial')
        focus_field(pid, MESSAGE_NAME)
        _, _, focused_shot = observe(pid, directory, 'message-focused', shot_name='focused')

        type_text(pid, 'Hi @a', delay_ms=25, activate_first=False)
        _, open_info, open_shot = observe(pid, directory, 'keys-open')
        vis = check_popup_visual(
            focused_shot,
            open_shot,
            open_info['message_bounds'],
            open_info['popup_box'],
            side=open_info['popup_side'],
            min_changed=800,
            min_h=85,
        )
        popup_bbox = vis['bbox']

        send_key(pid, 'Down', activate_first=False)
        _, _, down_shot = observe(pid, directory, 'keys-down')
        diff_images(open_shot, down_shot, min_changed=100, region=popup_bbox)

        send_key(pid, 'Return', activate_first=False)
        _, _, accepted_shot = observe(pid, directory, 'keys-accepted')
        diff_images(down_shot, accepted_shot, min_changed=800, region=popup_bbox)

        send_key(pid, 'ctrl+z', activate_first=False)
        observe(pid, directory, 'keys-undone')

        # Separately reopen with a new trigger, Escape without changing text, and
        # confirm typing 'd' does not reopen the dismissed query.
        type_text(pid, ' @a', delay_ms=25, activate_first=False)
        _, _, reopened_shot = observe(pid, directory, 'keys-reopened')

        send_key(pid, 'Escape', activate_first=False)
        _, _, escaped_shot = observe(pid, directory, 'keys-escaped')
        diff_images(reopened_shot, escaped_shot, min_changed=800, region=open_info['popup_box'])

        type_text(pid, 'd', delay_ms=20, activate_first=False)
        time.sleep(0.25)
        observe(pid, directory, 'keys-after-escape-d')
        return

    if slug == 'pending':
        observe(pid, directory, 'initial')
        focus_field(pid, MESSAGE_NAME)
        _, _, focused_shot = observe(pid, directory, 'message-focused', shot_name='focused')
        cached = window_box(pid)

        type_text(pid, '#', delay_ms=0, activate_first=False)
        observe_pending_immediate(pid, directory, cached)

        _, ready_info, ready_shot = observe(pid, directory, 'pending-ready', timeout=6.0)
        vis = check_popup_visual(
            focused_shot,
            ready_shot,
            ready_info['message_bounds'],
            ready_info['popup_box'],
            side=ready_info['popup_side'],
            min_changed=600,
            min_h=70,
        )
        ready_crop = directory / 'pending-ready-popup-crop.png'
        crop_for_ocr(ready_shot, ready_crop, vis['bbox'])
        ocr_threads = check_ocr(
            'tesseract',
            ready_crop,
            present=[r'release.?notes', r'login.?bug', r'design.?review', r'onboarding'],
        )
        print(f'Verified pending threads popup OCR: {ocr_threads!r}', flush=True)

        send_key(pid, 'Tab', activate_first=False)
        _, _, accepted_shot = observe(pid, directory, 'pending-accepted')
        diff_images(ready_shot, accepted_shot, min_changed=600, region=vis['bbox'])
        return

    if slug == 'closed-keys':
        initial_rows, _, initial_shot = observe(pid, directory, 'initial')
        focus_field(pid, MESSAGE_NAME)
        type_text(pid, CLOSED_MESSAGE_LINES[0], delay_ms=20, activate_first=False)
        send_key(pid, 'Return', activate_first=False)
        type_text(pid, CLOSED_MESSAGE_LINES[1], delay_ms=20, activate_first=False)
        _, msg_info, msg_shot = observe(
            pid, directory, 'closed-message-newline', refs={'initial': initial_rows}
        )
        diff_images(initial_shot, msg_shot, min_changed=200)
        msg_crop = directory / 'closed-message-crop.png'
        crop_for_ocr(msg_shot, msg_crop, msg_info['message_bounds'])
        ocr_msg = check_ocr('tesseract', msg_crop, present=[r'Quill', r'Vesper'])
        print(f'Verified closed-keys Message newline OCR: {ocr_msg!r}', flush=True)

        focus_field(pid, SEARCH_NAME)
        type_text(pid, CLOSED_SEARCH_TEXT, delay_ms=20, activate_first=False)
        observe(pid, directory, 'closed-search-focused')

        send_key(pid, 'Tab', activate_first=False)
        observe(pid, directory, 'closed-search-tabbed')
        return

    if slug == 'dialog':
        observe(pid, directory, 'initial')
        click_button(pid, OPEN_DIALOG_NAME)
        focus_field(pid, PERSON_NAME, in_dialog=True)
        _, _, dialog_open_shot = observe(pid, directory, 'dialog-open')

        type_text(pid, '@', delay_ms=20, activate_first=False)
        _, list_info, list_open_shot = observe(pid, directory, 'dialog-list-open')
        vis = check_popup_visual(
            dialog_open_shot,
            list_open_shot,
            list_info['person_bounds'],
            list_info['popup_box'],
            side=list_info['popup_side'],
            min_changed=800,
            min_h=110,
        )
        dialog_crop = directory / 'dialog-list-open-popup-crop.png'
        crop_for_ocr(list_open_shot, dialog_crop, vis['bbox'])
        ocr_dialog = check_ocr(
            'tesseract', dialog_crop, present=[r'Ada', r'Alan', r'Grace', r'Linus']
        )
        print(
            f'Verified dialog popup above dialog bbox={vis["bbox"]} changed={vis["changed"]}px '
            f'ocr={ocr_dialog!r}',
            flush=True,
        )

        # First Escape closes only the completion list; dialog stays open.
        send_key(pid, 'Escape', activate_first=False)
        _, _, list_closed_shot = observe(pid, directory, 'dialog-list-closed')
        diff_images(list_open_shot, list_closed_shot, min_changed=800, region=vis['bbox'])
        after_esc1_crop = directory / 'dialog-list-closed-popup-crop.png'
        crop_for_ocr(list_closed_shot, after_esc1_crop, vis['bbox'])
        check_ocr('tesseract', after_esc1_crop, absent=[r'Alan', r'Grace', r'Linus'])

        # Second Escape closes the dialog.
        send_key(pid, 'Escape', activate_first=False)
        _, _, dialog_closed_shot = observe(pid, directory, 'dialog-closed')
        diff_images(list_closed_shot, dialog_closed_shot, min_changed=1000)
        return

    raise SystemExit(f'Unknown text-completion case slug {slug!r}')


def main():
    Atspi.init()
    op = sys.argv[1]
    if op == 'run':
        pid = int(sys.argv[2])
        directory = sys.argv[3]
        slug = sys.argv[4]
        run_case(pid, directory, slug)
    else:
        raise SystemExit(f'Unknown op {op!r}')


if __name__ == '__main__':
    main()
