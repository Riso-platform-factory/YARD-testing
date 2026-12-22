"""Run pinned YARD startup safety targets using the job's existing Cargo cache.

Core runs after the build. Desktop runs inside the tour harness's live session.
No target directory, profile folder or desktop environment is replaced here.
"""
import os
from pathlib import Path
import subprocess
import sys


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
    with (results / f'startup-tests-{phase}.log').open('w', encoding='utf-8') as log:
        for command in commands(phase, system):
            title = 'Running ' + ' '.join(command) + '\n'
            print(title, end='', flush=True)
            log.write(title)
            log.flush()
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding='utf-8', errors='replace') as process:
                for line in process.stdout:
                    print(line, end='', flush=True)
                    log.write(line)
                code = process.wait()
            log.flush()
            if code:
                return code
    return 0


if __name__ == '__main__':
    sys.exit(run(sys.argv[1], sys.platform))
