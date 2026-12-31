"""Failure propagation and time budgets for the sample Cargo checks."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class SampleCallers(unittest.TestCase):
    def test_linux_caller_records_failure_and_success(self):
        linux = (ROOT / 'scripts/linux.sh').read_text()
        body = linux.split('case_body() (', 1)[1].split('\n)\n', 1)[0]
        runner = linux.split('run_case() {', 1)[1].split('\n}\n', 1)[0]
        for status in (0, 42):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as temporary:
                folder = Path(temporary)
                fake_python = folder / 'fake-python'
                fake_python.write_text('#!/bin/sh\nprintf "fake checks\\n"\nexit "$TEST_STATUS"\n')
                fake_python.chmod(0o755)
                script = '\n'.join([
                    'set -Eeuo pipefail',
                    'scripts="$1/scripts"; feature_root="$1/features"; slug=three-system-checks',
                    'source_dir="$2"; python="$2/fake-python"',
                    'source "$scripts/sample-case.sh"',
                    'cleanup_case() { :; }',
                    'case_body() (' + body + '\n)',
                    'run_case() {' + runner + '\n}',
                    'run_case three-system-checks-shell-tests sample_case',
                ])
                result = subprocess.run(
                    ['bash', '-c', script, 'test', str(ROOT), str(folder)],
                    env=dict(os.environ, RESULTS=str(folder / 'results'), TEST_STATUS=str(status)),
                    text=True, capture_output=True, timeout=5,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                recorded = (folder / 'results/three-system-checks-shell-tests/result.txt').read_text()
                self.assertEqual(recorded.splitlines()[0], 'PASS' if status == 0 else 'FAIL')

    def test_windows_caller_throws_and_run_case_records_fail(self):
        caller = (ROOT / 'scripts/sample-case.ps1').read_text()
        self.assertIn('$testExit = $LASTEXITCODE', caller)
        self.assertIn('if ($testExit -ne 0) { throw "Cargo tests failed (exit $testExit)" }', caller)
        windows = (ROOT / 'scripts/windows.ps1').read_text()
        runner = windows.split('function Run-Case(', 1)[1].split('\nfunction Build-Feature', 1)[0]
        self.assertIn("[string]$FailureStatus = 'FAIL'", runner)
        self.assertIn('$status = $FailureStatus', runner)
        self.assertIn('Write-Result $caseDir $status $detail', runner)

    def test_macos_caller_exits_nonzero_after_failed_cargo_list(self):
        for status in (0, 42):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as temporary:
                folder = Path(temporary)
                for name, source in (
                    ('uname', '#!/bin/sh\necho Darwin\n'),
                    ('python3', '#!/bin/sh\nprintf "%s\\n" "$*" >> "$CALLS"\n'
                                'case "$*" in *shell-tests*) exit "$TEST_STATUS";; esac\n'),
                ):
                    path = folder / name
                    path.write_text(source)
                    path.chmod(0o755)
                calls = folder / 'calls'
                result = subprocess.run(
                    ['bash', str(ROOT / 'features/three-system-checks/macos.sh')],
                    env=dict(os.environ, PATH=str(folder) + os.pathsep + os.environ['PATH'],
                             YARD_SOURCE=str(folder), CARGO_TARGET_DIR=str(folder),
                             CALLS=str(calls), TEST_STATUS=str(status)),
                    text=True, capture_output=True, timeout=5,
                )
                self.assertEqual(result.returncode, status, result.stderr)
                commands = calls.read_text().splitlines()
                self.assertEqual(len(commands), 3 if status == 0 else 2)
                self.assertIn('shell-tests', commands[1])

    def test_job_limits_fit_sequential_startup_shell_and_profile_lists(self):
        workflow = (ROOT / '.github/workflows/runner-tests.yml').read_text()
        for system, startup_count, shell_count, profile_count in (
            ('linux', 5, 4, 2), ('windows', 6, 5, 1),
        ):
            section = re.split(r'\n  \w', workflow.split(f'\n  {system}:', 1)[1], maxsplit=1)[0]
            minutes = int(re.search(r'timeout-minutes: (\d+)', section)[1])
            maximum = startup_count * 10 + shell_count * 30 + profile_count * 30
            self.assertGreater(minutes, maximum)


if __name__ == '__main__':
    unittest.main()
