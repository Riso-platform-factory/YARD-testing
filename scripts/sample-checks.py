"""Headless sample checks and saved-file observations, never seed expected state."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time


def snapshot(home):
    files = {}
    for folder in ('data', 'config'):
        for path in (home / folder).glob('*.json'):
            data = path.read_bytes()
            json.loads(data)
            files[str(path.relative_to(home))] = hashlib.sha256(data).hexdigest()
    if not files:
        raise ValueError('No application-created saved JSON files observed')
    return files


def close_policy(home, after):
    """Read a completed, fresh last-window decision, not process liveness."""
    groups = {}
    for number, line in enumerate((home / 'logs/lifecycle.jsonl').read_text().splitlines(), 1):
        if number <= after:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue  # The writer may still be completing the last line.
        if row.get('kind') == 'group-start' and row.get('name') == 'last-window-closed':
            groups[row['id']] = row.get('fields', {}).get('keep_alive')
        if row.get('kind') == 'group-end' and row.get('id') in groups and row.get('outcome') == 'success':
            keep_alive = groups[row['id']]
            if type(keep_alive) is bool:
                return 'resident' if keep_alive else 'exit'
    raise ValueError('No completed last-window-closed decision after Close')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['build', 'shell-tests', 'sample-tests', 'snapshot', 'unchanged', 'close-policy'])
    parser.add_argument('path', type=Path)
    parser.add_argument('--evidence', type=Path)
    parser.add_argument('--after', type=int, default=0)
    args = parser.parse_args()
    if args.mode in ('build', 'shell-tests', 'sample-tests'):
        commands = {
            'build': [['cargo', 'build', '--locked', '-p', 'pocket_tasks']],
            'shell-tests': [['cargo', 'test', '--locked', '-p', 'yard_shell']],
            'sample-tests': [['cargo', 'test', '--locked', '-p', 'pocket_tasks', '-p', 'pocket_tasks_extension']],
        }
        for command in commands[args.mode]:
            subprocess.run(command, cwd=args.path, check=True, timeout=1800)
        return
    deadline = time.monotonic() + 12
    while True:
        try:
            current = close_policy(args.path, args.after) if args.mode == 'close-policy' else snapshot(args.path)
            break
        except (OSError, ValueError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(.2)
    if args.mode == 'close-policy':
        print(current)
        return
    if args.mode == 'snapshot':
        args.evidence.write_text(json.dumps(current, indent=2) + '\n')
    elif current != json.loads(args.evidence.read_text()):
        raise SystemExit('Second launch changed saved JSON files')
    print('Verified application-created saved JSON files:', len(current))


if __name__ == '__main__':
    main()
