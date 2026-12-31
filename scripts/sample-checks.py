"""Headless sample checks and saved-file observations, never seed expected state."""
import argparse
import os
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from logs import iter_lifecycle_lines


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
    for number, line in enumerate(iter_lifecycle_lines(home / 'logs'), 1):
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
    parser.add_argument('mode', choices=['build', 'shell-tests', 'sample-tests', 'profile-lock', 'snapshot', 'unchanged', 'close-policy'])
    parser.add_argument('path', type=Path)
    parser.add_argument('--evidence', type=Path)
    parser.add_argument('--after', type=int, default=0)
    args = parser.parse_args()
    if args.mode in ('build', 'shell-tests', 'sample-tests', 'profile-lock'):
        commands = {
            'build': [['cargo', 'build', '--locked', '-p', 'pocket_tasks']],
            'shell-tests': [
                ['cargo', 'test', '--locked', '--no-fail-fast', '-p', 'yard_shell'],
                ['cargo', 'test', '--locked', '--no-fail-fast', '-p', 'yard_data', '-p', 'yard_keymap', '-p', 'yard_ui'],
                # Separate runs: dev-dependency features unify across one cargo invocation.
                ['cargo', 'test', '--locked', '--no-fail-fast', '-p', 'yard_log'],
                ['cargo', 'test', '--locked', '--no-fail-fast', '-p', 'yard_settings'],
            ],
            'sample-tests': [['cargo', 'test', '--locked', '-p', 'pocket_tasks', '-p', 'pocket_tasks_extension']],
        }
        if args.mode == 'profile-lock':
            if sys.platform not in ('linux', 'win32'):
                parser.error('profile-lock runs only on Linux and Windows runners')
            commands['profile-lock'] = [
                ['cargo', 'test', '--locked', '-p', 'yard_paths',
                 '--test', 'profile_lock', '--test', 'profile_lock_logging'],
            ]
            if sys.platform == 'linux':
                commands['profile-lock'][0] += ['--test', 'profile_lock_fifo']
                commands['profile-lock'].append(
                    ['cargo', 'test', '--locked', '-p', 'yard',
                     '--test', 'profile_lock_process', '--', '--include-ignored'])
        env = None
        if args.mode == 'shell-tests':
            if sys.platform == 'linux':
                # The portal and system-events suites must find dbus-daemon, never skip.
                env = dict(os.environ, YARD_REQUIRE_DBUS='1')
            elif sys.platform == 'win32':
                # The native print-to-file test is ignored by default; it says "not run"
                # when the runner has no Microsoft Print to PDF printer.
                commands['shell-tests'].append(
                    ['cargo', 'test', '--locked', '-p', 'yard_shell',
                     '--test', 'printing_print_windows', '--', '--ignored', '--nocapture'])
        failures = []
        for command in commands[args.mode]:
            print('Running ' + ' '.join(command), flush=True)
            try:
                subprocess.run(command, cwd=args.path, check=True, timeout=1800, env=env)
            except subprocess.CalledProcessError as error:
                failures.append(f'FAIL (exit {error.returncode}): ' + ' '.join(command))
            except subprocess.TimeoutExpired as error:
                failures.append(f'FAIL (timeout {error.timeout}s): ' + ' '.join(command))
        if failures:
            raise SystemExit('\n'.join(failures))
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
    elif current != json.loads(args.evidence.read_text(encoding="utf-8-sig")):
        raise SystemExit('Second launch changed saved JSON files')
    print('Verified application-created saved JSON files:', len(current))


if __name__ == '__main__':
    main()
