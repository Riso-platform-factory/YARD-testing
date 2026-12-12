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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['build', 'shell-tests', 'sample-tests', 'snapshot', 'unchanged'])
    parser.add_argument('path', type=Path)
    parser.add_argument('--evidence', type=Path)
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
            current = snapshot(args.path)
            break
        except (OSError, ValueError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(.2)
    if args.mode == 'snapshot':
        args.evidence.write_text(json.dumps(current, indent=2) + '\n')
    elif current != json.loads(args.evidence.read_text()):
        raise SystemExit('Second launch changed saved JSON files')
    print('Verified application-created saved JSON files:', len(current))


if __name__ == '__main__':
    main()
