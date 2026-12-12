"""Lead-only macOS native chrome and two-process saved-file smoke.

System Events needs Accessibility permission. Reports actual JSON validity,
not write isolation: macOS has no cross-process saved-file lock yet (S10).
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def osa(body, pid):
    script = f'tell application "System Events"\n tell first application process whose unix id is {pid}\n{body}\n end tell\nend tell'
    return subprocess.check_output(['osascript', '-e', script], text=True, timeout=12).strip()


def wait_for(read, expected, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if read() == expected:
                return
        except subprocess.CalledProcessError:
            pass
        time.sleep(.2)
    raise RuntimeError('Native window observation did not reach expected state')


def main():
    if sys.platform != 'darwin':
        raise SystemExit('This probe requires macOS')
    source = Path(sys.argv[1])
    binary = Path(os.environ['CARGO_TARGET_DIR']) / 'debug/pocket_tasks'
    with tempfile.TemporaryDirectory(prefix='yard-three-system-') as folder:
        env = dict(os.environ, POCKET_TASKS_HOME=folder, POCKET_TASKS_LIFECYCLE='info,yard_shell=debug')
        processes = []
        try:
            first = subprocess.Popen([binary], cwd=source, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            processes.append(first)
            wait_for(lambda: osa('return count of windows', first.pid), '1')
            for name in ('AXCloseButton', 'AXMinimizeButton', 'AXZoomButton'):
                actual = osa(f'return exists (first button of window 1 whose subrole is "{name}")', first.pid)
                if actual != 'true':
                    raise RuntimeError('Missing native caption subrole: ' + name)
            osa('set frontmost to true\nkeystroke "n" using {command down, shift down}', first.pid)
            wait_for(lambda: osa('return count of windows', first.pid), '2')
            osa('click (first button of window 1 whose subrole is "AXCloseButton")', first.pid)
            wait_for(lambda: osa('return count of windows', first.pid), '1')
            # A real second process shares the home. No file or log is staged.
            second = subprocess.Popen([binary], cwd=source, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            processes.append(second)
            wait_for(lambda: osa('return count of windows', second.pid), '1')
            for process in (second, first):
                osa('set frontmost to true\nkeystroke "q" using command down', process.pid)
                if process.wait(timeout=15) != 0:
                    raise RuntimeError('Sample failed to quit cleanly')
            files = list((Path(folder) / 'data').glob('*.json'))
            if not files:
                raise RuntimeError('No application-created saved files')
            for path in files:
                json.loads(path.read_bytes())
            print('PASS: native traffic lights, open/close window, two real processes, saved JSON parses.')
            print('OPEN: S10 macOS shared-home writes have no lock; this smoke does not prove updates cannot be lost.')
        finally:
            for process in processes:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


if __name__ == '__main__':
    main()
