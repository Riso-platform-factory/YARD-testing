"""Regressions for the Linux-only desktop proxy test job gate."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import importlib.util
import json
from unittest.mock import patch
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
TARGETS = ['gsettings_subprocess', 'desktop_proxy', 'desktop_source',
           'desktop_source_logging', 'desktop_direct_logging']
spec = importlib.util.spec_from_file_location('http_checks', ROOT / 'features/http-client/checks.py')
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


class DesktopProxyJob(unittest.TestCase):
    def test_status_crop_anchors_standalone_fetch_not_ready_to_fetch(self):
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / 'public.png'
            header = 'level\tpage_num\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\ttext\n'
            image.with_name('public-button-screen.tsv').write_text(header +
                '5\t1\t18\t1\t1\t20\t10\t40\t20\tFetch\n' +
                '5\t1\t19\t1\t1\t20\t40\t40\t20\tReady to\n' +
                '5\t1\t19\t1\t1\t70\t40\t40\t20\tfetch\n')
            # The existing shared decoder normalizes either adapter's PNG
            # depth to RGB. Verify contrast processing and crop geometry.
            rows = [bytes([100, 100, 100, 220, 220, 220]) * 150] * 80
            calls = []
            fake = SimpleNamespace(crop_png_reader=lambda: lambda _: (300, 80, 3, rows),
                                   write_crop_png=lambda *args: calls.append(args))
            with patch.dict('sys.modules', results=fake):
                checks.status_crop(image)
            _, width, height, pixels = calls[0]
            self.assertEqual((width, height), ((260 - 4) * 3, (80 - 36) * 3))
            self.assertEqual(set(pixels[0]), {0, 255})

    def test_status_separators_preserve_codes_bytes_refusal_and_timing(self):
        for value in ('200 OK · 577 bytes · 87 ms', '200 OK : 577 bytes : 87 ms'):
            self.assertTrue(checks.status_matches(value, 'public'))
        self.assertTrue(checks.status_matches(f'200 OK · {len(checks.BODY)} bytes · 12 ms', 'local'))
        self.assertTrue(checks.status_matches('invalid network.proxy URL · 2 ms', 'invalid'))
        self.assertTrue(checks.status_matches('HTTPS to HTTP redirect refused : 9 ms', 'redirect'))
        for value, result in (
            ('201 OK · 577 bytes · 87 ms', 'public'),
            ('200 OK · 999 bytes · 87 ms', 'local'),
            ('200 OK · 577 bytes', 'public'),
            ('redirect refused · 9 ms', 'redirect'),
            ('network error · 2 ms', 'invalid'),
        ):
            self.assertFalse(checks.status_matches(value, result))

    def test_native_status_preferred_and_wrong_native_never_uses_ocr(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'native.json'
            path.write_text(json.dumps(['200 OK · 577 bytes · 87 ms']))
            with patch.object(checks, 'status_crop', side_effect=AssertionError('must not crop')):
                checks.screen('unused', 'public.png', 'public', str(path))
                path.write_text(json.dumps(['500 Internal Server Error · 12 ms']))
                with self.assertRaises(SystemExit):
                    checks.screen('unused', 'public.png', 'public', str(path))

    def test_absent_native_uses_cropped_upscaled_ocr_and_rejects_wrong_text(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'native.json'
            image = Path(temporary) / 'public.png'
            path.write_text('[]')
            with patch.object(checks, 'status_crop', return_value=Path('status-crop.png')) as crop, \
                 patch.object(checks.subprocess, 'check_output', return_value='200 OK : 577 bytes : 87 ms') as ocr:
                checks.screen('ocr', str(image), 'public', str(path))
                crop.assert_called_once_with(str(image))
                self.assertIn('status-crop.png', ocr.call_args.args[0])
                ocr.return_value = '500 Error · 87 ms'
                with self.assertRaises(SystemExit):
                    checks.screen('ocr', str(image), 'public', str(path))
                ocr.return_value = 'invalid network.proxy URL: Oms'
                checks.screen('ocr', str(image), 'invalid', str(path))
                ocr.return_value = '2OO OK : 577 bytes : 87 ms'
                with self.assertRaises(SystemExit):
                    checks.screen('ocr', str(image), 'public', str(path))

    def test_workflow_after_build_before_desktop_only_when_http_selected(self):
        workflow = (ROOT / '.github/workflows/runner-tests.yml').read_text()
        linux, windows = workflow.split('\n  windows:', 1)
        build = linux.index('- name: Build pinned YARD for startup checks')
        tests = linux.index('- name: Test Linux desktop proxy without a desktop session')
        tours = linux.index('- name: Run tours')
        self.assertLess(build, tests)
        self.assertLess(tests, tours)
        self.assertIn('cargo build --locked --package yard --features dev', linux[build:tests])
        self.assertNotIn('if:', linux[build:tests])
        for block in (linux[tests:tours],):
            self.assertIn("if: contains(format(',{0},', needs.select.outputs.features), ',http-client,')", block)
            self.assertIn('working-directory: yard', block)
            self.assertIn('continue-on-error: true', block)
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
                expected_status = 'PASS' if status == 0 else 'FAIL'
                recorded = (folder / 'results/http-desktop-proxy-tests/result.txt').read_text().splitlines()
                self.assertEqual(recorded[0], expected_status)
                self.assertIn('http-desktop-proxy-tests.log', recorded[1])
                self.assertTrue((folder / 'results/http-desktop-proxy-tests/checks.txt').is_file())

    def test_failed_proxy_tests_render_and_verify_refuses(self):
        manifest = json.loads((ROOT / 'features/http-client/feature.json').read_text(encoding='utf-8'))
        self.assertIn('http-desktop-proxy-tests', manifest['cases']['linux'])
        self.assertNotIn('http-desktop-proxy-tests', manifest['cases']['windows'])
        self.assertIn('http-desktop-proxy-tests', manifest['no_app_cases'])
        self.assertIn('$case_name != http-desktop-proxy-tests',
                      (ROOT / 'features/http-client/linux.sh').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            results = folder / 'results'
            cargo = folder / 'cargo'
            cargo.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit "$FAKE_CARGO_STATUS"\n')
            cargo.chmod(0o755)
            env = dict(
                os.environ,
                PATH=str(folder) + os.pathsep + os.environ['PATH'],
                RESULTS=str(results),
                FAKE_CARGO_STATUS='42',
                YARD_FEATURES='http-client',
                GITHUB_SERVER_URL='https://example.invalid',
                GITHUB_REPOSITORY='org/repo',
                GITHUB_RUN_ID='123',
                GITHUB_STEP_SUMMARY=str(folder / 'summary.md'),
            )
            run = subprocess.run(['bash', str(ROOT / 'features/http-client/linux-proxy-tests.sh')],
                                 cwd=folder, env=env, text=True, capture_output=True, timeout=10)
            self.assertEqual(run.returncode, 42, run.stderr)
            render = subprocess.run(['python3', str(ROOT / 'scripts/results.py'), 'render', 'linux'],
                                    cwd=ROOT, env=env, text=True, capture_output=True, timeout=10)
            self.assertEqual(render.returncode, 0, render.stderr)
            data = json.loads((results / 'results.json').read_text(encoding='utf-8'))
            row = next(r for r in data['results'] if r['case'] == 'http-desktop-proxy-tests')
            self.assertEqual(row['status'], 'FAIL')
            self.assertIn('http-desktop-proxy-tests.log', row['detail'])
            self.assertIn('http-desktop-proxy-tests.log', row['evidence'])
            verify = subprocess.run(['python3', str(ROOT / 'scripts/results.py'), 'verify'],
                                    cwd=ROOT, env=env, text=True, capture_output=True, timeout=10)
            self.assertEqual(verify.returncode, 1, verify.stderr)


if __name__ == '__main__':
    unittest.main()
