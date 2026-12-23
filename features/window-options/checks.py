"""Verify the ordered two-window session across native resize and quit."""
import json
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


if __name__ == '__main__':
    check(*sys.argv[1:])
