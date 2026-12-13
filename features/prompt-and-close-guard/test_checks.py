"""Offline negative-evidence tests; these are not desktop run evidence."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from checks import check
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
                line(1, 'export finished', {'result': result, 'pages': 18}),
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


if __name__ == '__main__':
    unittest.main()
