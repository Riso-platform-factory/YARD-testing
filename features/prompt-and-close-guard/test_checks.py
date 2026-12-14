"""Offline negative-evidence tests; these are not desktop run evidence."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from checks import check
import draft_ocr
import report as prompt_report


class ExportEvidence(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / 'home'
        self.logs = self.home / 'logs'
        self.logs.mkdir(parents=True)
        self.output = self.root / 'temp'
        self.folder = self.output / 'yard-pdf-fixture'
        self.folder.mkdir(parents=True)
        (self.logs / 'yard.log').write_text('')
        self.env = patch.dict(os.environ, RESULTS=str(self.root))
        self.env.start()
        self.addCleanup(self.env.stop)

    def records(self, result='cancelled', answer=1):
        def group(number, name, fields=None):
            return dict(kind='group-start', id=number, name=name, fields=fields or {})

        def line(number, message, fields):
            return dict(kind='line', group=number, level='DEBUG', target='yard_shell', message=message, fields=fields)

        return [group(1, 'pdf-export', {'destination': 'given'}),
                group(2, 'job-submit', {'operation': 'pdf-export'}),
                group(3, 'job-run', {'operation': 'pdf-export'}),
                group(4, 'job-quit-check'), group(5, 'prompt', {'default': 0}),
                line(5, 'answered', {'answer': answer}), group(6, 'job-cancel'),
                line(3, 'finished', {'result': result}),
                line(1, 'export finished', {'result': result, 'pages': 9}),
                line(4, 'finished', {'outcome': 'quit'})]

    def run_check(self, rows, case='prompt-export-cancel'):
        (self.logs / 'lifecycle.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
        check(case, self.home, self.output, 'linux')

    def test_cancel_requires_real_folder_and_no_publication_or_staging(self):
        self.run_check(self.records())
        self.folder.rmdir()
        with self.assertRaisesRegex(AssertionError, 'output folder'):
            self.run_check(self.records())
        self.folder.mkdir()
        for name in ('a4-1.pdf', '.yard-pdf-leftover'):
            with self.subTest(name=name):
                path = self.folder / name
                path.write_text('unexpected output')
                with self.assertRaises(AssertionError):
                    self.run_check(self.records())
                path.unlink()

    def test_wait_requires_pdf_and_matching_prompt_answer(self):
        rows = self.records('saved', 2)
        with self.assertRaisesRegex(AssertionError, 'saved PDF'):
            self.run_check(rows, 'prompt-export-wait')
        (self.folder / 'a4-1.pdf').write_bytes(b'%PDF-1.7\nfixture')
        self.run_check(rows, 'prompt-export-wait')
        rows[5]['fields']['answer'] = 1
        with self.assertRaisesRegex(AssertionError, 'prompt answer'):
            self.run_check(rows, 'prompt-export-wait')

    def test_prompt_text_path_and_unexpected_error_fail(self):
        for mutation in ('answer-text', 'path', 'ERROR', 'wrong-order'):
            rows = self.records()
            if mutation == 'answer-text': rows[5]['message'] += ' Discard'
            if mutation == 'path': rows[8]['fields']['path'] = 'private'
            if mutation == 'ERROR': rows[8]['level'] = 'ERROR'
            if mutation == 'wrong-order': rows[3], rows[8] = rows[8], rows[3]
            with self.subTest(mutation=mutation), self.assertRaises(AssertionError):
                self.run_check(rows)

    def test_report_records_known_yard_25_without_hiding_failures(self):
        case_dir = self.root / 'prompt-draft-return-discard'
        case_dir.mkdir()
        (case_dir / 'known-yard-25.txt').write_text('YARD#25 prevents AT-SPI text verification on Linux.\n')
        feature = {'cases': {'linux': ['prompt-draft-return-discard'], 'windows': ['prompt-draft-return-discard']}}
        for status, detail in (('PASS', 'All checks passed.'), ('FAIL', 'Unexpected diagnostic ERROR')):
            with self.subTest(status=status):
                stub = SimpleNamespace(
                    ROOT=self.root,
                    read_case=lambda name, os_name, s=status, d=detail: dict(
                        case=name, status=s, detail=d, evidence=[]
                    ),
                )
                linux_row = prompt_report.rows(stub, feature, 'linux')[0]
                self.assertEqual(linux_row['status'], status)
                self.assertEqual(linux_row['known_issues'], [{'issue': 'YARD#25', 'count': 1, 'phase': 'native observation'}])
                self.assertIn('YARD#25', linux_row['detail'])
                self.assertEqual('Behaviour passed.' in linux_row['detail'], status == 'PASS')
                self.assertIn('prompt-draft-return-discard/known-yard-25.txt', linux_row['evidence'])
                windows_row = prompt_report.rows(stub, feature, 'windows')[0]
                self.assertNotIn('known_issues', windows_row)
                self.assertNotIn('YARD#25', windows_row['detail'])


class DraftOcrWait(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.image = self.root / 'draft-typed.png'
        self.env = patch.dict(os.environ, RESULTS=str(self.root))
        self.env.start()
        self.addCleanup(self.env.stop)

    def fake_clock(self):
        state = {'now': 0.0, 'sleeps': []}

        def monotonic():
            return state['now']

        def sleep(seconds):
            state['sleeps'].append(seconds)
            state['now'] += seconds

        def advance(seconds):
            state['now'] += seconds

        return state, monotonic, sleep, advance

    def fake_runner(self, outcomes, *, step_seconds=0.0, advance=lambda _: None):
        """Stub subprocess.run for import + results.py ocr with scripted per-attempt outcomes."""
        calls = []
        attempt = {'count': 0}

        def run(command, capture_output=True, text=True, timeout=None, check=False):
            calls.append((list(command), timeout))
            if command[0] == 'import':
                attempt['count'] += 1
                spec = outcomes[min(attempt['count'] - 1, len(outcomes) - 1)]
                advance(step_seconds)
                temp_path = Path(command[-1])
                cap = spec.get('capture', 'ok')
                if cap == 'timeout':
                    temp_path.write_bytes(b'partial')
                    raise subprocess.TimeoutExpired(command, timeout)
                if cap == 'error':
                    temp_path.write_bytes(b'partial')
                    return subprocess.CompletedProcess(command, 1, '', 'X11 BadWindow')
                if cap == 'empty':
                    temp_path.write_bytes(b'')
                    return subprocess.CompletedProcess(command, 0, '', '')
                temp_path.write_bytes(spec['png'])
                return subprocess.CompletedProcess(command, 0, '', '')
            spec = outcomes[min(attempt['count'] - 1, len(outcomes) - 1)]
            advance(step_seconds)
            ocr_mode = spec.get('ocr', 'fail')
            if ocr_mode == 'timeout':
                raise subprocess.TimeoutExpired(command, timeout)
            image_path = Path(command[4])
            if 'txt' in spec:
                image_path.with_suffix('.txt').write_text(spec['txt'], encoding='utf-8')
            if ocr_mode == 'ok':
                return subprocess.CompletedProcess(
                    command, 0, f"{image_path.name} / {image_path.with_suffix('.txt').name}: OCR found ['runner draft 81']\n", ''
                )
            return subprocess.CompletedProcess(
                command, 1, '', f"{image_path.name} OCR: missing ['runner draft 81']; observed {spec.get('txt', '')!r}\n"
            )

        return run, calls

    def test_retries_mid_render_capture_beyond_old_six_second_budget_and_keeps_last_capture(self):
        clock, monotonic, sleep, advance = self.fake_clock()
        outcomes = [
            {'png': b'frame-1-partial', 'txt': 'Pocket Tasks\nrunner dr|\n', 'ocr': 'fail'},
            {'png': b'frame-2-complete', 'txt': 'Pocket Tasks\nrunner draft 81\n', 'ocr': 'ok'},
        ]
        # 3.5s per subprocess = 7s per attempt, exceeding the old 6s card() budget on attempt 1.
        run, calls = self.fake_runner(outcomes, step_seconds=3.5, advance=advance)
        output, attempts = draft_ocr.wait_for_draft_ocr(
            '0x1234', self.image, ['runner draft 81'], phrase=True,
            run=run, monotonic=monotonic, sleep=sleep,
        )
        self.assertEqual(attempts, 2)
        self.assertIn("OCR found ['runner draft 81']", output)
        self.assertEqual(clock['sleeps'], [draft_ocr.DEFAULT_INTERVAL])
        self.assertEqual(self.image.read_bytes(), b'frame-2-complete')
        self.assertEqual(self.image.with_suffix('.txt').read_text(encoding='utf-8'), 'Pocket Tasks\nrunner draft 81\n')
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['draft-typed.png', 'draft-typed.txt'])
        # Exact results.py ocr command with --phrase is preserved.
        ocr_cmd, ocr_timeout = calls[1]
        self.assertEqual(ocr_cmd[1:], [str(draft_ocr.RESULTS_SCRIPT), 'ocr', 'tesseract', str(self.image), 'runner draft 81', '--phrase'])
        self.assertEqual(ocr_timeout, draft_ocr.DEFAULT_OCR_TIMEOUT)

    def test_slow_attempts_still_run_at_least_three_times_then_stop_bounded(self):
        for third_succeeds in (True, False):
            with self.subTest(third_succeeds=third_succeeds):
                image = self.root / f'slow-{third_succeeds}.png'
                clock, monotonic, sleep, advance = self.fake_clock()
                outcomes = [
                    {'png': b'frame-1', 'txt': 'runner dr|', 'ocr': 'fail'},
                    {'png': b'frame-2', 'txt': 'runner dra|', 'ocr': 'fail'},
                    {'png': b'frame-3', 'txt': 'runner draft 81' if third_succeeds else 'runner draft|',
                     'ocr': 'ok' if third_succeeds else 'fail'},
                    {'png': b'frame-4-should-not-run', 'txt': 'runner draft 81', 'ocr': 'ok'},
                ]
                # 6s per subprocess = 12s per attempt; 20s deadline passes during attempt 2,
                # yet min_attempts=3 guarantees a 3rd attempt and stops after it if it fails.
                run, _ = self.fake_runner(outcomes, step_seconds=6.0, advance=advance)
                if third_succeeds:
                    _, attempts = draft_ocr.wait_for_draft_ocr(
                        '0x1234', image, ['runner draft 81'], phrase=True,
                        timeout=20.0, min_attempts=3, run=run, monotonic=monotonic, sleep=sleep,
                    )
                    self.assertEqual(attempts, 3)
                else:
                    with self.assertRaisesRegex(draft_ocr.DraftOcrTimeout, r'after 3 attempts.*runner draft\|'):
                        draft_ocr.wait_for_draft_ocr(
                            '0x1234', image, ['runner draft 81'], phrase=True,
                            timeout=20.0, min_attempts=3, run=run, monotonic=monotonic, sleep=sleep,
                        )
                self.assertEqual(len(clock['sleeps']), 2)
                self.assertEqual(image.read_bytes(), b'frame-3')

    def test_fast_failures_retry_until_deadline_and_fail_keeping_last_capture(self):
        clock, monotonic, sleep, advance = self.fake_clock()
        seen = []

        def run(command, capture_output=True, text=True, timeout=None, check=False):
            advance(1.0)
            if command[0] == 'import':
                seen.append(len(seen) + 1)
                Path(command[-1]).write_bytes(f'frame-{seen[-1]}'.encode())
                return subprocess.CompletedProcess(command, 0, '', '')
            Path(command[4]).with_suffix('.txt').write_text(f'attempt {seen[-1]} partial', encoding='utf-8')
            return subprocess.CompletedProcess(
                command, 1, '', f"draft-typed.png OCR: missing ['runner draft 81']; observed 'attempt {seen[-1]} partial'\n"
            )

        with self.assertRaisesRegex(draft_ocr.DraftOcrTimeout, r'timeout 20s, min_attempts 3'):
            draft_ocr.wait_for_draft_ocr(
                '0x1234', self.image, ['runner draft 81'], phrase=True,
                timeout=20.0, min_attempts=3, interval=0.5,
                run=run, monotonic=monotonic, sleep=sleep,
            )
        # 2s per attempt + 0.5s interval -> 9 attempts reach 22.0s >= 20s.
        self.assertGreater(len(seen), 3)
        self.assertGreaterEqual(clock['now'], 20.0)
        self.assertEqual(self.image.read_bytes(), f'frame-{seen[-1]}'.encode())
        self.assertEqual(self.image.with_suffix('.txt').read_text(encoding='utf-8'), f'attempt {seen[-1]} partial')

    def test_capture_failure_keeps_last_valid_capture_cleans_temp_and_never_runs_stale_ocr(self):
        for failure in ('timeout', 'error', 'empty'):
            with self.subTest(failure=failure):
                image = self.root / f'cap-{failure}.png'
                clock, monotonic, sleep, advance = self.fake_clock()
                outcomes = [
                    {'png': b'valid-1', 'txt': 'runner dr|', 'ocr': 'fail'},
                    {'capture': failure},
                    {'capture': failure},
                ]
                run, calls = self.fake_runner(outcomes, step_seconds=5.0, advance=advance)
                with self.assertRaises(draft_ocr.DraftOcrTimeout):
                    draft_ocr.wait_for_draft_ocr(
                        '0x1234', image, ['runner draft 81'], phrase=True,
                        timeout=10.0, min_attempts=3, run=run, monotonic=monotonic, sleep=sleep,
                    )
                # OCR only ran on attempt 1; attempts 2 and 3 failed capture and never re-read stale PNG.
                ocr_calls = [cmd for cmd, _ in calls if cmd[0] != 'import']
                self.assertEqual(len(ocr_calls), 1)
                self.assertEqual(image.read_bytes(), b'valid-1')
                self.assertEqual(image.with_suffix('.txt').read_text(encoding='utf-8'), 'runner dr|')
                self.assertFalse(image.with_name(f'.{image.stem}.tmp.png').exists())

    def test_ocr_timeout_does_not_leave_stale_transcript_from_earlier_capture(self):
        clock, monotonic, sleep, advance = self.fake_clock()
        outcomes = [
            {'png': b'frame-1', 'txt': 'stale-text', 'ocr': 'fail'},
            {'png': b'frame-2', 'ocr': 'timeout'},
            {'png': b'frame-3', 'ocr': 'timeout'},
        ]
        run, _ = self.fake_runner(outcomes, step_seconds=5.0, advance=advance)
        with self.assertRaisesRegex(draft_ocr.DraftOcrTimeout, 'OCR timed out'):
            draft_ocr.wait_for_draft_ocr(
                '0x1234', self.image, ['runner draft 81'], phrase=True,
                timeout=10.0, min_attempts=3, run=run, monotonic=monotonic, sleep=sleep,
            )
        self.assertEqual(self.image.read_bytes(), b'frame-3')
        self.assertFalse(self.image.with_suffix('.txt').exists())

    def test_strict_phrase_matching_through_real_results_ocr(self):
        script = self.root / 'fake-tesseract.py'
        payload = self.root / 'ocr-payload.txt'
        script.write_text(
            f"#!{sys.executable}\n"
            f"from pathlib import Path\n"
            f"print(Path({str(payload)!r}).read_text(encoding='utf-8'), end='')\n",
            encoding='utf-8',
        )
        script.chmod(0o755)
        self.image.write_bytes(b'png-bytes')
        for rejected in ('Pocket Tasks\nrunner dr|\n', 'Pocket Tasks\nrunner draft 810\n', 'Pocket Tasks\nrunner draft\n81\n'):
            with self.subTest(rejected=rejected):
                payload.write_text(rejected, encoding='utf-8')
                with self.assertRaisesRegex(draft_ocr.AttemptError, "missing \\['runner draft 81'\\]"):
                    draft_ocr.recognize_text(self.image, ['runner draft 81'], phrase=True, engine=str(script))
        payload.write_text('Pocket Tasks\nrunner draft 81\n', encoding='utf-8')
        result = draft_ocr.recognize_text(self.image, ['runner draft 81'], phrase=True, engine=str(script))
        self.assertIn("OCR found ['runner draft 81']", result)
        self.assertEqual(self.image.with_suffix('.txt').read_text(encoding='utf-8'), 'Pocket Tasks\nrunner draft 81\n')

    def test_cli_main_reports_success_and_exits_nonzero_on_failure(self):
        with patch.object(draft_ocr, 'wait_for_draft_ocr', return_value=('ok line', 2)):
            buf = io.StringIO()
            with patch('sys.stdout', buf):
                draft_ocr.main(['0x1234', str(self.image), 'runner draft 81', '--phrase'])
            self.assertEqual(buf.getvalue().strip(), 'ok line (attempt 2)')
        with patch.object(draft_ocr, 'wait_for_draft_ocr', side_effect=draft_ocr.DraftOcrTimeout('timed out')):
            with self.assertRaises(SystemExit) as ctx:
                draft_ocr.main(['0x1234', str(self.image), 'runner draft 81', '--phrase'])
            self.assertIn('draft-typed.png: timed out', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
