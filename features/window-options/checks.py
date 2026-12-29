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


def stable(label, rects, tolerance=1):
    for rect in rects:
        assert len(rect) == 4 and all(map(math.isfinite, rect)) and min(rect[2:]) > 0, (
            f'Invalid {label} rectangle: {rect}')
    for axis, values in zip(AXES, zip(*rects)):
        assert max(values) - min(values) <= tolerance, f'{label} {axis} drift: {values}'


def check_restarts(runs, state, platform):
    """Compare the full range, so A -> B -> C cannot accumulate two 1 px moves."""
    launches = [runs[key] for key in 'ABC']
    maximized = state == 'maximized'
    normal = runs['before_maximize'] if maximized else launches[0]
    native = [run['native'] for run in launches]
    scale = native[0]['scale']
    assert scale > 0 and all(run['native']['scale'] == scale for run in runs.values()), 'Display scale changed'
    assert normal['native']['state'] == 'windowed', 'Expected a windowed starting rectangle'
    stable('initial OS placement', [TARGET, normal['native']['outer']], scale)
    for name, item in zip('ABC', native):
        assert item['state'] == state, f'{name} OS state: {item["state"]}, expected {state}'
    stable('OS outer', [item['outer'] for item in native], scale)
    if platform == 'windows':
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
        assert saved['bounds']['state'] == state, f'{name} saved state: {saved["bounds"]["state"]}'
        if name != 'A':
            restored = [line['fields'] for line in run['restore']
                        if line.get('message') == 'restored' and line['level'] == 'DEBUG']
            assert len(restored) == 1 and restored[0].get('state') == state and (
                restored[0].get('display') == display), f'{name} window-bounds-restore: {restored}'
    # A maximized desktop rectangle can repeat perfectly while losing the original
    # restore rectangle. Include the saved normal bounds in that comparison.
    saved_runs = [normal] + launches if maximized else launches
    stable('window.json', [[run['saved']['bounds'][axis] for axis in AXES] for run in saved_runs])


def record(action, directory, phase, platform):
    directory = Path(directory)
    home = directory / 'home'
    path = directory / 'window-restart.json'
    runs = json.loads(path.read_bytes()) if path.exists() else {}
    run = runs.setdefault(phase, {})
    if action == 'observe':
        run['native'] = json.load(sys.stdin)
    else:
        # Extract the fields from this launch before the next one truncates the log.
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
        from results import trace_lines
        trace = home / 'logs/lifecycle.jsonl'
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
        try:
            check_restarts(runs, directory.name.removeprefix('window-restart-'), platform)
        except AssertionError as error:
            raise SystemExit(f'{error}. See window-restart.json.') from error
        print('Stable saved and native bounds through two restarts. See window-restart.json.')


if __name__ == '__main__':
    if sys.argv[1] in ('observe', 'quit'):
        record(*sys.argv[1:])
    else:
        check(*sys.argv[1:])
