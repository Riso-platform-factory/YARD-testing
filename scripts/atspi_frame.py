"""Wait for rendered OCR evidence after native state, without extending its deadline."""
from pathlib import Path
import shutil
import subprocess
import time


def observe_frame(read, capture, validate, shot, *, deadline, phase,
                  retry_errors=(AssertionError,), interval=.12):
    """Re-read native bounds on each attempt and retain the first rejected frame."""
    shot = Path(shot)
    rejected = shot.with_name(shot.stem + '-before-frame.png')
    last_error = None
    last_frame_error = None
    while time.monotonic() < deadline:
        try:
            state = read()
            remaining = deadline - time.monotonic()
            assert remaining > 0, 'Native observation used the phase deadline'
            capture(shot, remaining)
            try:
                remaining = deadline - time.monotonic()
                assert remaining > 0, 'Screenshot validation used the phase deadline'
                validate(state, shot, remaining)
            except (AssertionError, subprocess.TimeoutExpired) as error:
                last_frame_error = str(error)
                if shot.is_file() and not rejected.exists():
                    shutil.copyfile(shot, rejected)
                raise AssertionError('Screenshot not yet consistent with AT-SPI: ' + str(error)) from error
            return state
        except retry_errors as error:
            last_error = error
        except subprocess.TimeoutExpired as error:
            last_error = error
        time.sleep(min(interval, max(0, deadline - time.monotonic())))
    if last_frame_error is not None:
        raise AssertionError(
            f'Screenshot stayed behind the accessibility tree for phase={phase}: {last_frame_error}. '
            f'Kept first rejected frame {rejected.name}, latest frame {shot.name} and native tree evidence.'
        ) from last_error
    raise AssertionError(f'Timed out observing AT-SPI phase={phase}: {last_error}') from last_error


def main(argv=None):
    """Shell-driven crops use the same bounded retry and rejected-frame policy."""
    import argparse
    import sys
    parser = argparse.ArgumentParser()
    parser.add_argument('--shot', required=True)
    parser.add_argument('--timeout', type=float, default=8)
    parser.add_argument('commands', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    commands = args.commands
    if commands[:1] == ['--']:
        commands = commands[1:]
    split = commands.index('--check')
    capture_command, check_command = commands[:split], commands[split + 1:]
    assert capture_command and check_command

    def run(command, remaining):
        result = subprocess.run(command, timeout=remaining, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        assert result.returncode == 0, result.stdout
        return result.stdout

    def validate(state, shot, remaining):
        print(run(check_command, remaining), end='', flush=True)

    try:
        observe_frame(lambda: None, lambda shot, budget: run(capture_command, budget),
                      validate, args.shot, deadline=time.monotonic() + args.timeout,
                      phase=Path(args.shot).stem)
    except AssertionError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
