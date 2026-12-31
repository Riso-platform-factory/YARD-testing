"""Check rendered reveal checkpoints against earlier real screenshots and traces."""
import argparse
import json
import sys
from pathlib import Path
import re
import subprocess

SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from logs import iter_lifecycle_lines


def snapshot(feature, text):
    if feature == 'data-table':
        status = re.search(r'(\d+) rows.*?Active row:\s*Record (\d+)', text)
        # Match a row at the start of a rendered line, never the status caption.
        first = re.search(r'^\s*Record (\d+)\b', text, re.M)
        if not status or not first:
            raise ValueError('Missing table status or first rendered Record row')
        return dict(rows=int(status[1]), active=int(status[2]), first=int(first[1]))
    built = re.search(r'Built\s+(\d+)\s*\.\.\s*(\d+)', text)
    if not built:
        raise ValueError('Missing rendered built range')
    result = dict(first=int(built[1]), end=int(built[2]))
    if feature == 'virtual-list':
        status = re.search(r'(\d+) rows.*?Active\s+(\d+)', text)
        if not status:
            raise ValueError('Missing list status')
        result.update(rows=int(status[1]), active=int(status[2]))
    else:
        if not re.search(r'Visible\s+100000\b', text):
            raise ValueError('Tree is not fully expanded')
        first = re.search(r'^\s*(?:[vV>›⌄»«^]\s*)?(Workspace|Folder|Subfolder|Nested folder|File)\s*(\d+)\b',
                          text, re.M)
        if not first:
            raise ValueError('Missing first rendered tree row')
        label, number = first[1], int(first[2])
        # This case starts at Workspace 1; the tour IDs follow preorder.
        if label == 'File':
            result['visible'] = number
        elif label == 'Workspace':
            result['visible'] = (number - 1) * 10000
        else:
            result['visible'] = (number - 1) * 100 + {
                'Folder': 1, 'Subfolder': 2, 'Nested folder': 3}[label]
    return result


def reveal_events(records, message, *, reject_warnings=False):
    groups = {r['id'] for r in records if r.get('kind') == 'group-start' and r.get('name') == 'app-running'}
    lines = [r for r in records if r.get('kind') == 'line' and r.get('group') in groups]
    if reject_warnings and any(r.get('level') in ('WARN', 'ERROR') for r in lines):
        raise ValueError('WARN/ERROR in tree lifecycle trace')
    events = [r for r in lines if r.get('message') == message and r.get('level') == 'TRACE']
    if any(r.get('fields', {}).get('reveal') != 'Nearest' for r in events):
        raise ValueError('User movement did not request Reveal::Nearest')
    return events


def check(feature, stage, current, saved, records):
    baseline = saved.get('before')
    if feature == 'data-table':
        expected = dict(before=(100000, 3), inserted=(100003, 3), refocused=(100003, 3), down=(100003, 4))[stage]
        if (current['rows'], current['active']) != expected:
            raise ValueError(f'Table status mismatch: {current}, expected {expected}')
        if baseline and current['first'] != baseline['first']:
            raise ValueError('Insertion/key moved the first visible table row')
        events = reveal_events(records, 'table reveal requested')
        if stage == 'inserted' and len(events) != saved['before']['reveals']:
            raise ValueError('Data changes requested a table reveal')
        # Clicking the same cell requests its own reveal, even when selection is unchanged.
        if stage in ('refocused', 'down'):
            previous, index = ('inserted', 6) if stage == 'refocused' else ('refocused', 7)
            delta = events[saved[previous]['reveals']:]
            if len(delta) != 1 or str(delta[0]['fields'].get('index')) not in (str(index), f'Some({index})'):
                raise ValueError(f'Expected exactly one {stage} reveal at display index {index}: {delta}')
        current['reveals'] = len(events)
    elif feature == 'tree-view':
        events = reveal_events(records, 'tree reveal requested', reject_warnings=True)
        if stage == 'before' and (not events or events[-1]['fields'].get('index') != 0):
            raise ValueError('Click did not make tree row 0 active')
        if stage == 'down':
            delta = events[baseline['reveals']:]
            if [r['fields'].get('index') for r in delta] != [1, 2, 3, 4]:
                raise ValueError('Four Down keys did not move the tree by four rows')
            if not 0 <= current['first'] - baseline['first'] <= 1:
                raise ValueError('Tree scrolled more than the minimum one row')
            if not 0 <= current['visible'] - baseline['visible'] <= 1:
                raise ValueError('First rendered tree row moved more than one row')
        current['reveals'] = len(events)
    else:
        expected = dict(before=0, down=4, up=3)[stage]
        if current['rows'] != 100000 or current['active'] != expected:
            raise ValueError(f'List active row mismatch: {current}')
        if stage in ('down', 'up') and current['first'] != 2:
            raise ValueError('List must show Built 2.., not align active row to the top')
        if stage == 'up' and (current['first'], current['end']) != (
                saved['down']['first'], saved['down']['end']):
            raise ValueError('Up moved the list built range')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('feature', choices=['data-table', 'tree-view', 'virtual-list'])
    parser.add_argument('stage')
    parser.add_argument('case_dir', type=Path)
    parser.add_argument('image', type=Path)
    parser.add_argument('tesseract')
    args = parser.parse_args()
    text = subprocess.check_output([args.tesseract, str(args.image), 'stdout', '--psm', '6'],
                                   text=True, timeout=10, stderr=subprocess.DEVNULL)
    args.image.with_suffix('.txt').write_text(text, encoding='utf-8')
    path = args.case_dir / 'reveal-checkpoints.json'
    saved = json.loads(path.read_text()) if path.exists() else {}
    try:
        current = snapshot(args.feature, text)
        records = [json.loads(raw) for raw in iter_lifecycle_lines(args.case_dir / 'home/logs')]
        check(args.feature, args.stage, current, saved, records)
    except (ValueError, KeyError) as error:
        raise SystemExit(str(error)) from error
    saved[args.stage] = current
    path.write_text(json.dumps(saved, indent=2), encoding='utf-8')
    print(f'Observed {args.feature} {args.stage}: {current}')


if __name__ == '__main__':
    main()
