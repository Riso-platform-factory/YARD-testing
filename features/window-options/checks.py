"""Verify the two-window session and native main-window placement across restarts."""
import json
import math
from pathlib import Path
import sys


def check(phase, home, evidence):
    windows = json.loads((Path(home) / 'data/session.json').read_text())['windows']
    assert len(windows) == 2, 'Expected both open windows in session order.'
    sizes = [(w['bounds']['width'], w['bounds']['height']) for w in windows]
    path = Path(evidence)
    if phase == 'baseline':
        path.write_text(json.dumps(sizes))
    else:
        expected = json.loads(path.read_text())
        assert list(sizes[0]) == expected[0], 'Inactive first window overwrote saved bounds.'
        if phase == 'active':
            assert list(sizes[1]) != expected[1], 'Active window resize was not saved.'
            path.write_text(json.dumps(sizes))
        else:
            assert list(sizes[1]) == expected[1], 'Second window bounds changed unexpectedly.'
    print(f'Session {phase}: two ordered window sizes verified: {sizes}')


AXES = ('x', 'y', 'width', 'height')
TARGET = (80, 64, 860, 560)


def stable(label, rects, tolerance=1, *, size_only=False):
    for rect in rects:
        assert len(rect) == 4 and all(map(math.isfinite, rect)) and min(rect[2:]) > 0, (
            f'Invalid {label} rectangle: {rect}')
    for axis, values in zip(AXES, zip(*rects)):
        if size_only and axis in ('x', 'y'):
            continue
        assert max(values) - min(values) <= tolerance, f'{label} {axis} drift: {values}'


def linux_finding(runs, state):
    """Recognize the two native symptoms independently of the size verdict."""
    first, second, third = (runs[key]['native'] for key in 'ABC')
    if first['state'] != state or not all(
            n['state'] == 'windowed' and n['x_window'][:2] == [0, 0] for n in (second, third)):
        return None
    if state == 'maximized':
        return 'The maximized window reopened windowed at (0, 0) on both restarts.'
    return f"The X11 window moved from {tuple(first['x_window'][:2])} to (0, 0) on both restarts."


def saved_rect(run):
    return [run['saved']['bounds'][axis] for axis in AXES]


def linux_maximize_bounds_finding(runs, state):
    """Recognize saved maximized bounds drifting from before_maximize (YARD#234)."""
    if state != 'maximized':
        return None
    if not all(key in runs and isinstance(runs[key].get('saved'), dict)
               and isinstance(runs[key]['saved'].get('bounds'), dict)
               for key in ('before_maximize', 'A', 'B', 'C')):
        return None
    normal = runs['before_maximize']
    launches = [runs[key] for key in 'ABC']
    try:
        stable('window.json', list(map(saved_rect, launches)))
    except AssertionError:
        return None
    try:
        stable('window.json', list(map(saved_rect, [normal] + launches)))
    except AssertionError as error:
        return (f'Saved maximized windowed bounds {saved_rect(launches[0])} differed from '
                f'before_maximize {saved_rect(normal)}: {error}.')
    return None


def check_x11(launches, normal, lost_position, lost_maximize):
    native = [run['native'] for run in launches]
    clients = [item['client'] for item in native]
    stable('X11 display', [normal['native']['screen']] + [item['screen'] for item in native])
    stable('initial frame vs window.json', [normal['native']['x_window'], saved_rect(normal)])
    # Check sizes across all launches even when xfwm4 ignored the position.
    stable('X11 client', clients, size_only=lost_position)
    if lost_position:
        stable('reopened X11 client', clients[1:])
    if lost_maximize:
        # The only allowed unmaximized reopen is a screen-sized window.
        stable('X11 maximized screen', [native[0]['screen'], *clients, *map(saved_rect, launches)])
    elif native[0]['state'] == 'windowed':
        for name, run in zip('ABC', launches):
            stable(f'{name} frame vs window.json', [run['native']['x_window'], saved_rect(run)],
                   size_only=lost_position)


def check_restarts(runs, state, platform):
    """Compare the full range, so A -> B -> C cannot accumulate two 1 px moves."""
    launches = [runs[key] for key in 'ABC']
    maximized = state == 'maximized'
    normal = runs['before_maximize'] if maximized else launches[0]
    native = [run['native'] for run in launches]
    scale = native[0]['scale']
    assert scale > 0 and all(run['native']['scale'] == scale for run in runs.values()), 'Display scale changed'
    assert normal['native']['state'] == 'windowed', 'Expected a windowed starting rectangle'
    target = 'x_window' if platform == 'linux' else 'outer'
    stable('initial OS placement', [TARGET, normal['native'][target]], scale)
    known = platform == 'linux' and linux_finding(runs, state) is not None
    lost_maximize = known and maximized
    for name, item in zip('ABC', native):
        expected = 'windowed' if lost_maximize and name != 'A' else state
        assert item['state'] == expected, f'{name} OS state: {item["state"]}, expected {expected}'
    if platform == 'windows':
        stable('OS outer', [item['outer'] for item in native], scale)
        stable('OS client', [item['client'] for item in native], scale)
        stable('OS restore', [normal['native']['restore']] + [item['restore'] for item in native], scale)

    for name, run in runs.items():
        assert run.get('saved'), f'{name} missing window.json'
        assert run['saved']['version'] == 1, f'{name} unexpected window.json version'
    display = normal['saved']['display']
    assert display, 'Saved display UUID missing'
    assert normal['saved']['bounds']['state'] == 'windowed', 'Missing normal placement'
    for name, run in zip('ABC', launches):
        saved = run['saved']
        assert saved['display'] == display, f'{name} saved display changed'
        if 'session' in run:
            assert run['session']['display'] == display, f'{name} session display changed'
        assert saved['bounds']['state'] == state, f'{name} saved state: {saved["bounds"]["state"]}'
        if name != 'A':
            restored = [line['fields'] for line in run['restore']
                        if line.get('message') == 'restored' and line['level'] == 'DEBUG']
            assert len(restored) == 1 and restored[0].get('state') == state and (
                restored[0].get('display') == display), f'{name} window-bounds-restore: {restored}'
    # A maximized desktop rectangle can repeat perfectly while losing the original
    # restore rectangle. Include the saved normal bounds in that comparison.
    # On Linux xfwm4 (YARD#234), the WM reports the maximized frame before the
    # maximized state, so saved windowed bounds may match the maximized frame.
    saved_runs = [normal] + launches if maximized and not lost_maximize else launches
    if platform == 'linux' and maximized and not lost_maximize:
        stable('window.json', list(map(saved_rect, launches)))
    else:
        stable('window.json', list(map(saved_rect, saved_runs)))
    if platform == 'linux':
        check_x11(launches, normal, known and not maximized, lost_maximize)


def record(action, directory, phase, platform):
    directory = Path(directory)
    home = directory / 'home'
    path = directory / 'window-restart.json'
    runs = json.loads(path.read_bytes()) if path.exists() else {}
    run = runs.setdefault(phase, {})
    if action == 'observe':
        # json.loads accepts the optional UTF-8 BOM on Windows PowerShell's
        # byte stream, while json.load on an already decoded stream rejects it.
        run['native'] = json.loads(sys.stdin.buffer.read())
    else:
        # Extract the fields from this launch before the next one truncates the log.
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
        from results import trace_lines
        trace = home / 'logs/lifecycle.jsonl'
        session = home / 'data/session.json'
        if platform == 'linux' and session.exists():
            window, = json.loads(session.read_bytes())['windows']
            run['session'] = {key: window[key] for key in ('bounds', 'display')}
        run['restore'] = [line or group for _, (_, group), line in trace_lines(trace)
                          if group['name'] == 'window-bounds-restore']
        if phase != 'C':
            archive = directory / phase
            archive.mkdir(exist_ok=True)
            trace.replace(archive / trace.name)
    if action == 'quit' or phase == 'before_maximize':
        saved = home / 'data/window.json'
        run['saved'] = json.loads(saved.read_bytes()) if saved.exists() else None
    path.write_text(json.dumps(runs, indent=2) + '\n', encoding='utf-8')
    if action == 'quit' and phase == 'C':
        state = directory.name.removeprefix('window-restart-')
        finding = linux_finding(runs, state) if platform == 'linux' else None
        if finding:
            (directory / 'known-yard-227.txt').write_text(finding + '\n', encoding='utf-8')
            print(f'Known: YARD#227 {finding}')
        if platform == 'linux' and not finding:
            finding_234 = linux_maximize_bounds_finding(runs, state)
            if finding_234:
                (directory / 'known-yard-234.txt').write_text(finding_234 + '\n', encoding='utf-8')
                print(f'Known: YARD#234 {finding_234}')
        if platform == 'linux':
            print('X11 client sizes (A/B/C):', [runs[p]['native']['client'][2:] for p in 'ABC'])
        try:
            check_restarts(runs, state, platform)
        except AssertionError as error:
            raise SystemExit(f'{error}. See window-restart.json.') from error
        print('Saved and native size checks passed. See window-restart.json.')


if __name__ == '__main__':
    if sys.argv[1] in ('observe', 'quit'):
        record(*sys.argv[1:])
    else:
        check(*sys.argv[1:])
