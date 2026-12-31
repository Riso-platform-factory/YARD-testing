"""Run pinned YARD startup safety targets using the job's existing Cargo cache.

Core runs after the build. Desktop runs inside the tour harness's live session.
No target directory, profile folder or desktop environment is replaced here.
"""
import os
from pathlib import Path
import subprocess
import sys


COMMAND_TIMEOUT = 600


def commands(phase, system):
    prefix = ['cargo', 'test', '--locked']
    if phase == 'desktop':
        return [prefix + ['-p', 'yard', '--test', 'profile_lock_process', '--', '--include-ignored']]
    if phase != 'core':
        raise ValueError('Expected core or desktop phase.')
    result = [
        prefix + ['-p', 'yard_shell', '--features', 'test-support', '--test', 'profile_lock_retry'],
        prefix + ['-p', 'yard_paths', '--test', 'profile_lock', '--test', 'write_atomic_mode'],
        prefix + ['-p', 'yard_settings', '--test', 'write_symlink'],
        prefix + ['-p', 'yard_app', '--features', 'test-support', '--test', 'open_file_limit', '--test', 'startup_limits'],
        prefix + ['-p', 'yard', '--test', 'profile_lock_process', '--test', 'profile_lock_refusal_panic_logging', '--test', 'open_file_limit_logging'],
    ]
    if system == 'win32':
        result.insert(1, prefix + ['-p', 'yard_shell', '--features', 'test-support', '--lib', 'instance::'])
    return result


def run(phase, system):
    results = Path(os.environ['RESULTS'])
    results.mkdir(parents=True, exist_ok=True)
    failures = []
    log_path = results / f'startup-tests-{phase}.log'
    with log_path.open('w', encoding='utf-8') as log:
        for command in commands(phase, system):
            title = 'Running ' + ' '.join(command) + '\n'
            print(title, end='', flush=True)
            log.write(title)
            log.flush()
            output_start = log.tell()
            # A test child can inherit stdout beyond Cargo's timeout; a file
            # keeps that child from holding a pipe open and blocking collection.
            with subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT) as process:
                try:
                    code = process.wait(timeout=COMMAND_TIMEOUT)
                    reason = f'exit {code}'
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                    code = 124
                    reason = f'timeout {COMMAND_TIMEOUT}s'
            with log_path.open(encoding='utf-8', errors='replace') as output:
                output.seek(output_start)
                for line in output:
                    print(line, end='', flush=True)
            log.flush()
            if code:
                failures.append((code, f'FAIL ({reason}): ' + ' '.join(command)))
        for _, failure in failures:
            print(failure, file=sys.stderr, flush=True)
            log.write(failure + '\n')
    return failures[0][0] if failures else 0


if __name__ == '__main__':
    sys.exit(run(sys.argv[1], sys.platform))
