"""Regressions for the Linux-only desktop proxy test job gate."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TARGETS = ['gsettings_subprocess', 'desktop_proxy', 'desktop_source',
           'desktop_source_logging', 'desktop_direct_logging']


class DesktopProxyJob(unittest.TestCase):
    def test_workflow_after_build_before_desktop_only_when_http_selected(self):
        workflow = (ROOT / '.github/workflows/runner-tests.yml').read_text()
        linux, windows = workflow.split('\n  windows:', 1)
        build = linux.index('- name: Build pinned YARD for HTTP proxy tests')
        tests = linux.index('- name: Test Linux desktop proxy without a desktop session')
        tours = linux.index('- name: Run tours')
        self.assertLess(build, tests)
        self.assertLess(tests, tours)
        self.assertIn('cargo build --locked --package yard --features dev', linux[build:tests])
        for block in (linux[build:tests], linux[tests:tours]):
            self.assertIn("if: contains(format(',{0},', needs.select.outputs.features), ',http-client,')", block)
            self.assertIn('working-directory: yard', block)
            self.assertNotIn('continue-on-error', block)
        self.assertIn('features/http-client/linux-proxy-tests.sh', linux[tests:tours])
        self.assertNotIn('linux-proxy-tests.sh', windows)
        self.assertIn('CARGO_TARGET_DIR: ${{ github.workspace }}/target', workflow)

    def test_exact_five_targets_and_cargo_failure_propagates_through_tee(self):
        # This is a fake Cargo executable. No Rust build or test runs locally.
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            cargo = folder / 'cargo'
            cargo.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit "$FAKE_CARGO_STATUS"\n')
            cargo.chmod(0o755)
            for status in (0, 42):
                env = dict(os.environ, PATH=str(folder) + os.pathsep + os.environ['PATH'],
                           RESULTS=str(folder / 'results'), FAKE_CARGO_STATUS=str(status))
                result = subprocess.run(['bash', str(ROOT / 'features/http-client/linux-proxy-tests.sh')],
                                        cwd=folder, env=env, text=True, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, status, result.stderr)
                args = (folder / 'results/http-desktop-proxy-tests.log').read_text().splitlines()
                self.assertEqual(args, ['test', '--locked', '-p', 'yard_http', '--features', 'test-support',
                                        *[arg for target in TARGETS for arg in ('--test', target)]])


if __name__ == '__main__':
    unittest.main()
