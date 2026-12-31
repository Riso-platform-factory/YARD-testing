"""Check the evidence from the native file-dialog and login-item cases."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TourEvidence(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        with patch.dict(os.environ, RESULTS=temporary.name):
            self.report = load('scripts/results.py')

    def logs(self, name, records):
        directory = self.root / name / 'home/logs'
        directory.mkdir(parents=True, exist_ok=True)
        (directory / 'lifecycle.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in records))
        (directory / 'yard.log').write_text('')
        return directory

    def test_no_portal_needs_one_sanitized_warning_in_each_log(self):
        dialogs = load('features/file-dialogs/report.py')
        feature = self.report.selected_features('file-dialogs')[0]
        self.assertNotIn('expected_errors', feature)
        feature['cases']['linux'] = ['no-portal']
        group = dict(kind='group-start', id=1, name='file-dialog', fields=dict(
            extension='file_dialog_tour', kind='open', files=True, directories=False, multiple=False))
        shown = dict(kind='line', group=1, target='yard_shell::file_dialog', level='DEBUG', message='shown', fields={})
        warn = dict(shown, level='WARN', message='could not show file dialog: unavailable')
        line = '2026-12-31T00:00:00Z WARN  [yard_shell::file_dialog] could not show file dialog: unavailable\n'
        leak = "INFO [another] Couldn't open file picker due to missing xdg-desktop-portal implementation.\n"
        for old, current, events, expected in [
            (line, '', [warn], 'PASS'), ('', line, [warn], 'PASS'),
            ('', '', [warn], 'FAIL'), (line, line, [warn], 'FAIL'),
            (leak, line, [warn], 'FAIL'), (line, leak, [warn], 'FAIL'),
            ('', line.replace('::file_dialog', '::dev::file_dialog'), [warn], 'FAIL'),
            ('', line.replace('WARN', 'INFO'), [warn], 'FAIL'),
            ('', line, [], 'FAIL'), ('', line, [warn, warn], 'FAIL'),
            ('', line, [dict(warn, target='yard_shell::dev::file_dialog')], 'FAIL'),
            ('', line, [warn, dict(shown, level='INFO', message='cancelled')], 'FAIL'),
        ]:
            with self.subTest(old=old, current=current, events=events), \
                 patch.object(self.report, 'report_features', return_value=[feature]):
                logs = self.logs('no-portal', [group, shown, *events])
                (self.root / 'no-portal/result.txt').write_text('PASS\nObserved the card.')
                (logs / 'yard.log.old').write_text(old)
                (logs / 'yard.log').write_text(current)
                rows = dialogs.rows(self.report, feature, 'linux')
                self.assertEqual({r['status'] for r in rows} - {'PASS'}, set() if expected == 'PASS' else {'FAIL'})

    def test_no_portal_checks_install_instruction_instead_of_cancellation(self):
        script = r'''
source "$1"
case_name=no-portal case_dir=$2 tour_variable=FILE_DIALOG_TOUR
monitor() { :; }
start_app() { test "$FILE_DIALOG_TOUR" = open; }
click() { test "$1" = 'Open file'; }
trace() { echo "$*"; }
card() { echo "$*"; }
file_case
'''
        output = subprocess.check_output(['bash', '-euc', script, 'test', REPO / 'features/file-dialogs/linux.sh',
                                          self.root], text=True)
        self.assertIn('--level WARN --message could not show file dialog: unavailable', output)
        self.assertIn('card No file chooser is available. On Linux, install xdg-desktop-portal and the '
                      'backend for your desktop. --wrapped-phrase', output)
        self.assertNotIn('cancelled', output)

    def test_chosen_checks_count_and_outcome_in_trace_and_paths_on_card(self):
        script = r'''
source "$1"
trace() { printf '%s\n' "$*"; }
card() { printf '%s\n' "$*"; }
dialog_kind=open
chosen '/first path' /second
'''
        output = subprocess.check_output(['bash', '-ec', script, 'test', REPO / 'features/file-dialogs/linux.sh'],
                                         text=True)
        self.assertEqual(output.splitlines(), [
            'file-dialog --field extension=file_dialog_tour --field kind=open --message chosen '
            '--event-field count=2 --event-field outcome=chosen', 'card /first path /second'])
        dialogs = load('features/file-dialogs/report.py')
        for fields, expected in [({'count': 2, 'outcome': 'chosen'}, 'PASS'), ({'paths': '[]'}, 'FAIL')]:
            self.logs('open-many', [dict(kind='group-start', id=1, name='file-dialog'),
                                    dict(kind='line', group=1, message='chosen',
                                         target='yard_shell::file_dialog', fields=fields)])
            row = dict(interaction_status='PASS', status='PASS', detail='')
            dialogs.check_dialog_logs(self.report, 'open-many', row)
            self.assertEqual(row['status'], expected)

    def test_path_mismatch_card_requires_status_and_instruction(self):
        checks = load('features/autostart/checks.py')
        for text, expected, valid in [
            ('PathMismatch · Click Enable to use this copy at login.', 'PathMismatch', True),
            ('Path Mismatch\nClick Enable to use this copy\nat login.', 'PathMismatch', True),
            ('Launch at login: PathMismatch', 'PathMismatch', False),
            ('Click Enable to use this copy at login.', 'PathMismatch', False),
            ('PathMismatch · Click Disable to use this copy at login.', 'PathMismatch', False),
            ('Launch at login: Enabled', 'Enabled', True),
            ('Launch at login: Needs Approval', 'NeedsApproval', True),
            ('PathMismatch · Click Enable to use this copy at login.', 'Enabled', False),
        ]:
            tsv = 'level\tblock_num\tpar_num\tline_num\ttext\n' + ''.join(
                f'5\t1\t1\t{i}\t{line}\n' for i, line in enumerate(text.splitlines()))
            with self.subTest(text=text, expected=expected), patch.object(subprocess, 'check_output', return_value=tsv):
                args = ('tesseract', self.root / 'card.png', 'status', expected)
                if valid:
                    checks.screen(*args)
                else:
                    with self.assertRaises(SystemExit):
                        checks.screen(*args)

    def test_mismatch_paths_are_private_even_outside_autostart_and_after_rotation(self):
        autostart = load('features/autostart/report.py')
        directory = self.root / 'path-mismatch'
        logs = self.logs(directory.name, [dict(kind='group-start', id=1, name='other', fields={})])
        for program, old in [('/bin/yard', '/old/yard'), (r'C:\bin\yard.exe', r'C:\old\yard.exe')]:
            (directory / 'privacy-paths.txt').write_text(f'{program}\n/home/user\n/home/user/test\n{old}\n')
            for path in [logs / 'yard.log', logs / 'yard.log.old', logs / 'lifecycle.old.jsonl',
                         directory / 'stdout.log', directory / 'stderr.log']:
                for value in ['/home/user/test/layout.json', old, program]:
                    with self.subTest(path=path, value=value):
                        path.write_text(json.dumps(dict(kind='line', group=2, message=value.upper())))
                        failures, coverage = [], []
                        autostart.audit_process(self.report, directory, {}, coverage, [], failures)
                        self.assertEqual(coverage, [])
                        self.assertEqual(bool(failures), value in (program, old))
                        self.assertNotIn(value, str(failures))
                        path.write_text('')

    def test_linux_repair_checks_entry_and_cleans_up_even_on_failure(self):
        script = r'''
source "$1"
python=$2
case_dir=$3 RESULTS=$3 RUNNER_TEMP=$3 tour_variable=AUTOSTART_TOUR case_name=path-mismatch
cleanup_case() { :; }
start_app() { app_pid=42 YARD_HOME=$case_dir/home; mkdir -p "$(dirname "$entry")"; }
readlink() { echo /current/yard; }
autostart_check() { grep -Fx "Exec=\"$executable\"" "$entry"; }
wait_until() { printf '10 20\n'; }
timeout() { test "$*" = '5s xdotool mousemove --window 42 10 20 click 1'; }
yard_window=42
autostart_updated() {
    printf 'Exec="%s"\n' "$executable" > "$entry"
    echo "updated $*"
}
trace() {
    if [[ $* == *status=PathMismatch ]]; then grep -Fx 'Exec="/old/yard"' "$entry"; fi
    echo "$*"
}
autostart_status() { echo "$*"; if [[ $1 == refresh && $fail == yes ]]; then return 42; fi; }
autostart_quit() { echo quit; }
autostart_case
'''
        (self.root / 'autostart-product.json').write_text('{"identifier":"example.yard"}')
        for fail in ('no', 'yes'):
            result = subprocess.run(['bash', '-euc', script, 'test', REPO / 'features/autostart/linux.sh',
                                     sys.executable, self.root], cwd=self.root, env=dict(os.environ, fail=fail),
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 42 if fail == 'yes' else 0, result.stderr)
            self.assertIn('status=PathMismatch\nrefresh PathMismatch', result.stdout)
            paths = (self.root / 'privacy-paths.txt').read_text().splitlines()
            self.assertEqual((paths[0], paths[-1]), ('/current/yard', '/old/yard'))
            if fail == 'no':
                self.assertIn('updated True Enabled 2\nrepair Enabled', result.stdout)
                self.assertIn('quit\nExec="/current/yard"', result.stdout)
            self.assertFalse(list(self.root.glob('yard-autostart.*')))
