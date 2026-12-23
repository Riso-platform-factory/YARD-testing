"""AT-SPI snapshot, keyboard/pointer driver, and verification for #84 text-area-grow."""

import sys as _atspi_sys
from pathlib import Path as _AtspiPath
_atspi_sys.path.insert(0, str(_AtspiPath(__file__).resolve().parents[2] / 'scripts'))
from atspi_walk import skip_stale_node

import json
from pathlib import Path
import subprocess
import sys
import time
import shutil
import gi

gi.require_version('Atspi', '2.0')
from gi.repository import Atspi, GLib

from checks import (
    BUTTONS,
    FILL_NAME,
    GROW_LIMIT_EXTRA_LINE,
    GROW_LIMIT_SIX_LINES,
    GROW_LIMIT_TAIL_APPEND,
    GROW_SEND_BUTTON_LINES,
    GROW_SEND_CONFIRM_LINES,
    GROW_TYPE_LINES,
    GROW_WIDTH_LONG_LINE,
    MESSAGE_NAME,
    NARROW_NAME,
    NOTES_NAME,
    SEND_NAME,
    TEXT_AREAS,
    WIDE_NAME,
    check_ocr,
    check_tree,
    crop_for_ocr,
    diff_images,
    find_button,
    find_unique,
    notes_plan_from_initial,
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


def snapshot(pid):
    _, _, _, ww, wh = window_box(pid)
    rows = []

    @skip_stale_node
    def walk(node, parent):
        state = node.get_state_set()
        role = node.get_role_name() or ''
        text_iface = node.get_text_iface()
        content = read_atspi_text(node, Atspi)
        component = node.get_component_iface()
        b = component.get_extents(Atspi.CoordType.WINDOW) if component else None
        row = dict(
            id=len(rows),
            parent=parent,
            name=node.get_name() or '',
            description=node.get_description() or '',
            role=role,
            focused=state.contains(Atspi.StateType.FOCUSED),
            selected=state.contains(Atspi.StateType.SELECTED),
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


def focus_field(pid, name):
    field = wait_for(lambda: find_unique(snapshot(pid), name, TEXT_AREAS, 'text area'))
    click_node(pid, field)

    def focused():
        node = find_unique(snapshot(pid), name, TEXT_AREAS, 'text area')
        assert node.get('focused') is True, f'{name!r} did not receive focus yet'
        return node

    wait_for(focused, timeout=6.0, interval=0.08)
    print(f'Focused text area {name!r}.', flush=True)


def send_key(pid, keysym, *, activate_first=True):
    if activate_first:
        activate(pid)
    command('xdotool', 'key', '--clearmodifiers', keysym)


def type_text(pid, text, *, delay_ms=15, activate_first=True):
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


def type_lines(pid, lines, *, delay_ms=15):
    activate(pid)
    for idx, line in enumerate(lines):
        if idx > 0:
            send_key(pid, 'Return', activate_first=False)
        if line:
            type_text(pid, line, delay_ms=delay_ms, activate_first=False)


def wheel_at(pid, tx, ty, *, direction='up', repeats=12):
    wid, wx, wy, ww, wh = window_box(pid)
    assert 0 <= tx < ww and 0 <= ty < wh, (
        f'Wheel target ({tx},{ty}) outside window {ww}x{wh}'
    )
    button = '4' if direction == 'up' else '5'
    command('xdotool', 'windowactivate', '--sync', wid)
    # Never pass --sync to mousemove: xdotool hangs if the pointer is already there.
    command(
        'xdotool',
        'mousemove',
        str(wx + int(tx)),
        str(wy + int(ty)),
        'click',
        '--repeat',
        str(repeats),
        '--delay',
        '35',
        button,
    )
    print(f'Sent wheel {direction} x{repeats} at ({tx},{ty}).', flush=True)


def frame_ocr_requirement(phase, info):
    requirements = {
        'type-line-3': ('message_bounds', [r'Quokka', r'Bramble', r'Thistle'], []),
        'limit-filled': ('message_bounds', [r'Line\s*1\b'], [r'Line\s*10\b']),
        'limit-typed-end': ('message_bounds', [r'Line\s*10', r'Endcap'], [r'Line\s*1\b']),
        'notes-grown': ('caret_crop', [r'CairnEnd'], []),
    }
    if phase not in requirements:
        return None
    box, present, absent = requirements[phase]
    return info[box], present, absent


def observe(pid, directory, phase, *, shot_name=None, refs=None, plan=None, timeout=12.0):
    directory = Path(directory)
    stem = shot_name or phase
    shot = directory / f'{stem}.png'
    rejected = directory / f'{stem}-before-frame.png'
    deadline = time.monotonic() + timeout
    last_frame_error = None

    def check_once():
        nonlocal last_frame_error
        rows = snapshot(pid)
        out = directory / f'{stem}-atspi.json'
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        info = check_tree(rows, phase, refs=refs, plan=plan)
        remaining = deadline - time.monotonic()
        assert remaining > 0, 'Native observation used the phase deadline'
        capture_window(pid, shot, timeout=min(10, remaining))
        requirement = frame_ocr_requirement(phase, info)
        if requirement:
            box, present, absent = requirement
            crop = directory / f'{stem}-frame-crop.png'
            try:
                crop_for_ocr(shot, crop, box)
                remaining = deadline - time.monotonic()
                assert remaining > 0, 'Screenshot validation used the phase deadline'
                check_ocr('tesseract', crop, present=present, absent=absent, timeout=min(3, remaining))
                print(f'Screenshot matched AT-SPI phase={phase} crop={box}.', flush=True)
            except (AssertionError, subprocess.TimeoutExpired) as error:
                last_frame_error = str(error)
                if not rejected.exists():
                    shutil.copyfile(shot, rejected)
                raise AssertionError('Screenshot not yet consistent with AT-SPI: ' + str(error)) from error
        return rows, info

    try:
        rows, info = wait_for(check_once, timeout=max(0, deadline - time.monotonic()))
    except AssertionError as error:
        if last_frame_error is not None:
            raise AssertionError(
                f'Screenshot stayed behind the accessibility tree for phase={phase}: {last_frame_error}. '
                f'Kept first rejected frame {rejected.name}, latest frame {shot.name} and native tree {stem}-atspi.json.'
            ) from error
        raise
    print(
        f'AT-SPI verified phase={phase} status={info["status_text"]!r} '
        f'message={info["message_bounds"]} notes={info["notes_bounds"]}.',
        flush=True,
    )
    return rows, info, shot


def run_case(pid, directory, slug):
    directory = Path(directory)
    if slug == 'type':
        initial_rows, _, _ = observe(pid, directory, 'initial')
        focus_field(pid, MESSAGE_NAME)
        type_text(pid, GROW_TYPE_LINES[0])
        _, _, shot1 = observe(
            pid, directory, 'type-line-1', shot_name='line-1', refs={'initial': initial_rows}
        )
        send_key(pid, 'Return', activate_first=False)
        type_text(pid, GROW_TYPE_LINES[1], activate_first=False)
        line2_rows, _, shot2 = observe(
            pid, directory, 'type-line-2', shot_name='line-2', refs={'initial': initial_rows}
        )
        send_key(pid, 'Return', activate_first=False)
        type_text(pid, GROW_TYPE_LINES[2], activate_first=False)
        _, line3_info, shot3 = observe(
            pid,
            directory,
            'type-line-3',
            shot_name='line-3',
            refs={'initial': initial_rows, 'line-2': line2_rows},
        )
        diff_images(shot1, shot2, min_changed=200)
        diff_images(shot2, shot3, min_changed=200)
        crop = directory / 'line-3-crop.png'
        crop_for_ocr(shot3, crop, line3_info['message_bounds'])
        ocr_text = check_ocr('tesseract', crop, present=[r'Quokka', r'Bramble', r'Thistle'])
        print(f'Verified grow-type screenshot OCR: {ocr_text!r}', flush=True)
        return

    if slug == 'limit':
        initial_rows, _, _ = observe(pid, directory, 'initial')
        # Click Fill 10 lines while Message is unfocused and do not move the pointer afterward.
        click_button(pid, FILL_NAME)
        filled_rows, filled_info, filled_shot = observe(
            pid, directory, 'limit-filled', shot_name='filled-10', refs={'initial': initial_rows}
        )
        filled_crop = directory / 'filled-10-crop.png'
        crop_for_ocr(filled_shot, filled_crop, filled_info['message_bounds'])
        check_ocr('tesseract', filled_crop, present=[r'Line\s*1\b'], absent=[r'Line\s*10\b'])

        focus_field(pid, MESSAGE_NAME)
        send_key(pid, 'ctrl+End', activate_first=False)
        type_text(pid, GROW_LIMIT_TAIL_APPEND, activate_first=False)
        send_key(pid, 'Return', activate_first=False)
        type_text(pid, GROW_LIMIT_EXTRA_LINE, activate_first=False)
        _, end_info, end_shot = observe(
            pid,
            directory,
            'limit-typed-end',
            shot_name='typed-at-end',
            refs={'filled': filled_rows},
        )
        end_crop = directory / 'typed-at-end-crop.png'
        crop_for_ocr(end_shot, end_crop, end_info['message_bounds'])
        changed = diff_images(filled_crop, end_crop, min_changed=500)
        ocr_text = check_ocr(
            'tesseract',
            end_crop,
            present=[r'Line\s*10', r'Endcap'],
            absent=[r'Line\s*1\b'],
        )
        print(
            f'Verified grow-limit caret-line visibility: changed={changed}px, ocr={ocr_text!r}',
            flush=True,
        )

        click_button(pid, SEND_NAME)
        observe(
            pid, directory, 'limit-cleared', shot_name='cleared', refs={'initial': initial_rows}
        )
        focus_field(pid, MESSAGE_NAME)
        type_lines(pid, GROW_LIMIT_SIX_LINES)
        observe(
            pid,
            directory,
            'limit-six',
            shot_name='six-lines',
            refs={'initial': initial_rows, 'filled': filled_rows},
        )
        return

    if slug == 'send':
        initial_rows, _, _ = observe(pid, directory, 'initial')
        focus_field(pid, MESSAGE_NAME)
        type_lines(pid, GROW_SEND_BUTTON_LINES)
        observe(
            pid,
            directory,
            'send-before-button',
            shot_name='before-send',
            refs={'initial': initial_rows},
        )
        click_button(pid, SEND_NAME)
        observe(
            pid,
            directory,
            'send-after-button',
            shot_name='after-send',
            refs={'initial': initial_rows},
        )
        focus_field(pid, MESSAGE_NAME)
        type_lines(pid, GROW_SEND_CONFIRM_LINES)
        observe(
            pid,
            directory,
            'send-before-confirm',
            shot_name='before-confirm',
            refs={'initial': initial_rows},
        )
        send_key(pid, 'ctrl+Return', activate_first=False)
        observe(
            pid,
            directory,
            'send-after-confirm',
            shot_name='after-confirm',
            refs={'initial': initial_rows},
        )
        return

    if slug == 'width':
        initial_rows, _, _ = observe(pid, directory, 'initial')
        focus_field(pid, MESSAGE_NAME)
        type_text(pid, GROW_WIDTH_LONG_LINE, delay_ms=10)
        wide_before_rows, _, _ = observe(
            pid,
            directory,
            'width-wide-before',
            shot_name='wide-before',
            refs={'initial': initial_rows},
        )
        click_button(pid, NARROW_NAME)
        observe(
            pid,
            directory,
            'width-narrow',
            shot_name='narrow',
            refs={'wide-before': wide_before_rows},
        )
        click_button(pid, WIDE_NAME)
        observe(
            pid,
            directory,
            'width-wide-after',
            shot_name='wide-after',
            refs={'wide-before': wide_before_rows},
        )
        return

    if slug == 'notes':
        initial_rows, _, _ = observe(pid, directory, 'initial')
        plan = notes_plan_from_initial(initial_rows)
        (directory / 'notes-plan.json').write_text(
            json.dumps(plan, indent=2) + '\n', encoding='utf-8'
        )
        print(
            f'Planned {plan["total_lines"]} Notes lines (line_h={plan["line_h"]}, win={plan["win_bounds"]}).',
            flush=True,
        )
        focus_field(pid, NOTES_NAME)
        type_lines(pid, plan['lines'], delay_ms=12)
        grown_rows, grown_info, grown_shot = observe(
            pid,
            directory,
            'notes-grown',
            shot_name='notes-grown',
            refs={'initial': initial_rows},
            plan=plan,
            timeout=15.0,
        )
        caret_crop = directory / 'notes-caret-crop.png'
        crop_for_ocr(grown_shot, caret_crop, grown_info['caret_crop'])
        ocr_text = check_ocr('tesseract', caret_crop, present=[r'CairnEnd'])
        print(f'Verified grow-notes caret line visible in window OCR: {ocr_text!r}', flush=True)

        wheel_at(pid, grown_info['wheel_x'], grown_info['wheel_y'], direction='up', repeats=12)
        _, _, scrolled_shot = observe(
            pid,
            directory,
            'notes-scrolled',
            shot_name='notes-scrolled',
            refs={'notes-grown': grown_rows},
        )
        changed = diff_images(grown_shot, scrolled_shot, min_changed=500)
        print(f'Verified grow-notes wheel scroll changed {changed} pixels.', flush=True)
        return

    raise SystemExit(f'Unknown text-area-grow case slug {slug!r}')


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
