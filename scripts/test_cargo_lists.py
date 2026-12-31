"""Cargo command lists collect failures without hiding later checks."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sample = load('sample-checks')
startup = load('startup-tests')


class CargoLists(unittest.TestCase):
    def test_sample_lists_collect_exit_failures_and_timeouts(self):
        for platform, mode, count in (
            ('linux', 'shell-tests', 4), ('win32', 'shell-tests', 5),
            ('darwin', 'shell-tests', 4), ('linux', 'profile-lock', 2),
            ('win32', 'profile-lock', 1), ('linux', 'sample-tests', 1),
            ('linux', 'build', 1),
        ):
            for kind in ('pass', 'exit', 'timeout', 'multiple'):
                outcomes = [None] * count
                if kind in ('exit', 'multiple'):
                    outcomes[0] = subprocess.CalledProcessError(101, ['unused'])
                if kind in ('timeout', 'multiple'):
                    outcomes[0 if kind == 'timeout' else -1] = subprocess.TimeoutExpired(['unused'], 1800)
                with self.subTest(platform=platform, mode=mode, kind=kind), \
                     patch.object(sys, 'argv', ['sample-checks.py', mode, '.']), \
                     patch.object(sample.sys, 'platform', platform), \
                     patch.object(sample.subprocess, 'run', side_effect=outcomes) as run, \
                     contextlib.redirect_stdout(io.StringIO()):
                    if kind == 'pass':
                        self.assertIsNone(sample.main())
                    else:
                        with self.assertRaises(SystemExit) as raised:
                            sample.main()
                        failures = str(raised.exception).splitlines()
                        expected = [
                            (outcome, call.args[0])
                            for outcome, call in zip(outcomes, run.call_args_list)
                            if outcome is not None
                        ]
                        self.assertEqual(len(failures), len(expected))
                        for line, (outcome, command) in zip(failures, expected):
                            self.assertIn(' '.join(command), line)
                            self.assertIn('timeout 1800s' if isinstance(outcome, subprocess.TimeoutExpired)
                                          else 'exit 101', line)
                    self.assertEqual(run.call_count, count)

    def test_startup_lists_collect_exit_failures_and_timeouts(self):
        for system, phase in (('linux', 'core'), ('win32', 'core'), ('linux', 'desktop')):
            commands = startup.commands(phase, system)
            for kind in ('pass', 'exit', 'timeout', 'multiple'):
                if kind == 'multiple' and len(commands) == 1:
                    continue
                processes = [MagicMock() for _ in commands]
                for process in processes:
                    process.__enter__.return_value = process
                    process.wait.return_value = 0
                if kind in ('exit', 'multiple'):
                    processes[0].wait.return_value = 42
                if kind in ('timeout', 'multiple'):
                    timeout_index = 0 if kind == 'timeout' else -1
                    processes[timeout_index].wait.side_effect = [
                        subprocess.TimeoutExpired(commands[timeout_index], startup.COMMAND_TIMEOUT),
                        -9,
                    ]
                remaining = iter(processes)
                def launch_process(*args, **kwargs):
                    kwargs['stdout'].write('observed output\n')
                    kwargs['stdout'].flush()
                    return next(remaining)
                with self.subTest(system=system, phase=phase, kind=kind), \
                     tempfile.TemporaryDirectory() as directory, \
                     patch.dict(os.environ, RESULTS=directory), \
                     patch.object(startup.subprocess, 'Popen', side_effect=launch_process) as launch, \
                     contextlib.redirect_stdout(io.StringIO()), \
                     contextlib.redirect_stderr(io.StringIO()) as errors:
                    code = startup.run(phase, system)
                    self.assertEqual(code, 0 if kind == 'pass' else 42 if kind in ('exit', 'multiple') else 124)
                    self.assertEqual([call.args[0] for call in launch.call_args_list], commands)
                    log = (Path(directory) / f'startup-tests-{phase}.log').read_text()
                    failures = errors.getvalue().splitlines()
                    expected_count = 0 if kind == 'pass' else 2 if kind == 'multiple' else 1
                    self.assertEqual(len(failures), expected_count)
                    for failure in failures:
                        self.assertIn(failure, log)
                    if kind in ('exit', 'multiple'):
                        self.assertIn('FAIL (exit 42): ' + ' '.join(commands[0]), failures)
                    if kind in ('timeout', 'multiple'):
                        processes[timeout_index].kill.assert_called_once()
                        self.assertIn(f'FAIL (timeout {startup.COMMAND_TIMEOUT}s): ' + ' '.join(commands[timeout_index]), failures)
                    self.assertIn('observed output', log)

    def test_startup_real_process_failure_and_timeout_leave_later_output(self):
        for first, timeout in (("import sys; print('first'); sys.exit(42)", 5),
                               ("import time; print('first', flush=True); time.sleep(5)", .2)):
            with self.subTest(first=first), tempfile.TemporaryDirectory() as directory, \
                 patch.dict(os.environ, RESULTS=directory), \
                 patch.object(startup, 'COMMAND_TIMEOUT', timeout), \
                 patch.object(startup, 'commands', return_value=[
                     [sys.executable, '-c', first],
                     [sys.executable, '-c', "print('later command ran')"],
                 ]), contextlib.redirect_stdout(io.StringIO()), \
                 contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(startup.run('core', 'linux'), 42 if timeout == 5 else 124)
                log = (Path(directory) / 'startup-tests-core.log').read_text()
                self.assertIn('later command ran\n', log)
                self.assertEqual(log.count('FAIL ('), 1)

    def test_file_association_commands_continue_after_failure_or_timeout(self):
        script = Path(__file__).resolve().parents[1] / 'features/file-associations/linux.sh'
        for first_status in (0, 42, 124):
            with self.subTest(first_status=first_status), tempfile.TemporaryDirectory() as directory:
                folder = Path(directory)
                timeout = folder / 'timeout'
                timeout.write_text('#!/bin/sh\nshift\nprintf "RUN:%s\\n" "$*"\n'
                                   'case "$*" in *bundle_linux_install*) exit 0;; esac\n'
                                   'exit "$FIRST_STATUS"\n')
                timeout.chmod(0o755)
                result = subprocess.run(
                    ['bash', '-ec', 'source "$1"; files_package_tests', 'test', str(script)],
                    env=dict(os.environ, PATH=str(folder) + os.pathsep + os.environ['PATH'],
                             FIRST_STATUS=str(first_status)),
                    text=True, capture_output=True, timeout=5,
                )
                self.assertEqual(result.returncode, 0 if first_status == 0 else 1, result.stderr)
                self.assertEqual(result.stdout.count('RUN:cargo test'), 2)
                if first_status:
                    self.assertIn(f'FAIL (exit {first_status}): cargo test', result.stdout)


if __name__ == '__main__':
    unittest.main()
