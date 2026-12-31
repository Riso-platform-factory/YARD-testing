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

from logs import checked_running_lines, iter_lifecycle_lines


def selection_checkpoint(stage, text, records):
    checked_running_lines(records)
    # Both tables contain the same Records. Only the first status belongs to Single selection.
    single = re.split(r'Multiple\s+selection', ' '.join(text.split()), flags=re.I)[0]
    status = re.search(r'\b(\d+)\s+selected\W+Active row\W+Record\s*(\d+)\b', single, re.I)
    active, opened, sources = {
        'selected': (3, '', []),
        'enter': (3, 'Opened Record 3 with Enter', ['key']),
        'double': (4, 'Opened Record 4 with a double click', ['key', 'click']),
        # The previous opening remains visible when a single click moves the active row.
        'single': (5, 'Opened Record 4 with a double click', ['key', 'click']),
    }[stage]
    if not status or tuple(map(int, status.groups())) != (1, active):
        raise ValueError(f'Expected one selected row with Record {active} active in Single selection')
    prefix = single[:status.start()].casefold()
    if (opened and not prefix.rstrip(' ·•.-|:').endswith(opened.casefold())) or (
            not opened and 'opened' in prefix):
        raise ValueError(f'Unexpected opening status, expected {opened!r}')
    events = [r['fields'] for r in records if r.get('kind') == 'group-start'
              and r.get('name') == 'table-activate']
    if events != [dict(column=0, via=via) for via in sources]:
        raise ValueError(f'Expected column 0 activations {sources}, got {events}')
    return dict(active=active, opened=opened, activations=events)


def chat_checkpoint(stage, text, saved, records):
    checked_running_lines(records)
    count, state = dict(following=(27, 'on'), paused=(27, 'paused'),
                        appended=(29, 'paused'), jumped=(29, 'on'))[stage]
    caption = ' '.join(text.split())
    if not re.search(rf'\b{count}\s+messages\W+Following\s+{state}\b', caption, re.I):
        raise ValueError(f'Expected {count} messages with Following {state}')
    if ('jump to bottom' in caption.casefold()) != (state == 'paused'):
        raise ValueError('Jump to bottom must only appear while paused')
    # The first visible line may be a continuation ("Line 2 of Message 20").
    messages = [int(n) for n in re.findall(r'\bMessage\s*(\d+)\b', text, re.I)]
    if not messages or (state == 'on' and messages[-1] != count - 1):
        raise ValueError(f'Missing chat viewport or last message: {messages}')
    if stage == 'paused' and messages[0] >= saved['following']['first']:
        raise ValueError('Wheel did not reveal older messages')
    if stage == 'appended' and messages[0] != saved['paused']['first']:
        raise ValueError('Paused appends moved the first visible message')
    changes = [r['fields']['following'] for r in records if r.get('kind') == 'group-start'
               and r.get('name') == 'virtual-list-follow']
    # set_keep_at_bottom can emit true at initialization, before app-running.
    if stage != 'following':
        expected = saved['following']['changes'] + [False] + ([True] if stage == 'jumped' else [])
        if changes != expected:
            raise ValueError(f'Expected follow transitions {expected}, saw {changes}')
    return dict(count=count, state=state, first=messages[0], last=messages[-1], changes=changes)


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


def scroll_events(records):
    groups = {r['id'] for r in records if r.get('kind') == 'group-start' and r.get('name') == 'app-running'}
    return [r for r in records if r.get('kind') == 'line' and r.get('group') in groups
            and r.get('level') == 'TRACE' and r.get('message') == 'virtual list row scrolled by key']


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
        checked_running_lines(records)
        # Row 2 in virtual_list_tour is 24 lines tall (taller than the viewport).
        # Four Down presses from Row 0 move 0 -> 1 -> 2 (aligned to its top), then
        # scroll inside Row 2 twice; one Up press scrolls back up inside Row 2.
        expected = dict(before=0, down=2, up=2)[stage]
        if current['rows'] != 100000 or current['active'] != expected:
            raise ValueError(f'List active row mismatch: {current}')
        reveals = reveal_events(records, 'virtual list row revealed')
        scrolls = scroll_events(records)
        if stage == 'down':
            if current['first'] != 2:
                raise ValueError('List must show Built 2.., not align past the tall row')
            new_reveals = reveals[baseline['reveals']:]
            if [r['fields'].get('index') for r in new_reveals] != [2]:
                raise ValueError(f'Expected one reveal for tall Row 2, got {new_reveals}')
            new_scrolls = scrolls[baseline['scrolls']:]
            if (len(new_scrolls) != 2
                    or any(r['fields'].get('index') != 2 or not (r['fields'].get('delta', 0) > 0)
                           for r in new_scrolls)):
                raise ValueError(f'Expected two downward scrolls inside Row 2, got {new_scrolls}')
        elif stage == 'up':
            if current['first'] != 2 or (current['first'], current['end']) != (
                    saved['down']['first'], saved['down']['end']):
                raise ValueError('Up moved the list built range')
            new_reveals = reveals[saved['down']['reveals']:]
            if new_reveals:
                raise ValueError(f'Up inside tall Row 2 requested a reveal: {new_reveals}')
            new_scrolls = scrolls[saved['down']['scrolls']:]
            if (len(new_scrolls) != 1
                    or new_scrolls[0]['fields'].get('index') != 2
                    or not (new_scrolls[0]['fields'].get('delta', 0) < 0)):
                raise ValueError(f'Expected one upward scroll inside Row 2, got {new_scrolls}')
        current['reveals'] = len(reveals)
        current['scrolls'] = len(scrolls)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('feature', choices=['data-table', 'tree-view', 'virtual-list'])
    parser.add_argument('stage')
    parser.add_argument('case_dir', type=Path)
    parser.add_argument('image', type=Path)
    parser.add_argument('tesseract')
    args = parser.parse_args()
    text = subprocess.check_output([args.tesseract, str(args.image), 'stdout', '--psm', '6'],
                                   encoding='utf-8', timeout=10, stderr=subprocess.DEVNULL)
    args.image.with_suffix('.txt').write_text(text, encoding='utf-8')
    path = args.case_dir / 'reveal-checkpoints.json'
    saved = json.loads(path.read_text()) if path.exists() else {}
    try:
        records = [json.loads(raw) for raw in iter_lifecycle_lines(args.case_dir / 'home/logs')]
        if args.feature == 'data-table' and args.stage in ('selected', 'enter', 'double', 'single'):
            current = selection_checkpoint(args.stage, text, records)
        elif args.feature == 'virtual-list' and args.stage in ('following', 'paused', 'appended', 'jumped'):
            current = chat_checkpoint(args.stage, text, saved, records)
        else:
            current = snapshot(args.feature, text)
            check(args.feature, args.stage, current, saved, records)
    except (ValueError, KeyError) as error:
        raise SystemExit(str(error)) from error
    saved[args.stage] = current
    path.write_text(json.dumps(saved, indent=2), encoding='utf-8')
    print(f'Observed {args.feature} {args.stage}: {current}')


if __name__ == '__main__':
    main()
