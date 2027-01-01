"""Reject theme previews that only change a menu, or write before Enter."""

from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zlib

spec = importlib.util.spec_from_file_location('settings_ui_checks', Path(__file__).with_name('checks.py'))
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


def screenshot(path, color, highlighted=False):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    rows = []
    for y in range(120):
        row = bytearray()
        for x in range(160):
            rgb = (255, 204, 102) if highlighted and x > 80 and 30 < y < 70 else color
            row.extend(rgb)
        rows.append(b'\0' + row)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 160, 120, 8, 2, 0, 0, 0))
                     + chunk(b'IDAT', zlib.compress(b''.join(rows))) + chunk(b'IEND', b''))


class ThemePreview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / 'home'
        checks.seed_preview(self.home)
        self.settings = self.home / 'config/settings.json'
        self.before = self.settings.read_bytes()

    def observe(self, step, color, highlighted=False):
        path = self.root / (step + '.png')
        screenshot(path, color, highlighted)
        with redirect_stdout(io.StringIO()) as output:
            checks.preview_observation(self.home, step, path)
        self.assertIn('PASS ' + step, output.getvalue())
        self.assertTrue(path.with_suffix('.settings.json').is_file())

    def commit(self):
        data = json.loads(self.before)
        data['theme']['light'] = checks.LIGHT_B
        self.settings.write_text(json.dumps(data))

    def test_complete_sequence_and_inactive_menu_highlight(self):
        for step in checks.PREVIEW_STEPS:
            if step == '07-light-enter':
                self.commit()
            color = checks.PREVIEW_RGB if checks.PREVIEW_STEPS.index(step) >= 6 or step in (
                '03-light-highlight', '06-light-highlight') else checks.BASE_RGB
            self.observe(step, color, highlighted=step == '09-dark-highlight')

    def test_no_preview_and_no_escape_restoration_fail(self):
        self.observe('01-appearance', checks.BASE_RGB)
        with self.assertRaisesRegex(SystemExit, 'surface'):
            self.observe('03-light-highlight', checks.BASE_RGB, highlighted=True)
        with self.assertRaisesRegex(SystemExit, 'surface'):
            self.observe('04-light-escape', checks.PREVIEW_RGB)

    def test_even_formatting_writes_before_enter_fail(self):
        self.observe('01-appearance', checks.BASE_RGB)
        self.settings.write_bytes(self.before + b' ')
        for step in ('03-light-highlight', '04-light-escape'):
            with self.subTest(step=step), self.assertRaisesRegex(SystemExit, 'changed settings.json bytes'):
                self.observe(step, checks.PREVIEW_RGB)

    def test_enter_requires_light_and_preserves_other_fields(self):
        self.observe('01-appearance', checks.BASE_RGB)
        with self.assertRaisesRegex(SystemExit, 'persist only theme.light'):
            self.observe('07-light-enter', checks.PREVIEW_RGB)
        self.commit()
        data = json.loads(self.settings.read_text())
        data['theme']['mode'] = 'dark'
        self.settings.write_text(json.dumps(data))
        with self.assertRaisesRegex(SystemExit, 'persist only theme.light'):
            self.observe('07-light-enter', checks.PREVIEW_RGB)

    def test_dark_must_move_highlight_but_preserve_surface_and_bytes(self):
        self.observe('01-appearance', checks.BASE_RGB)
        self.commit()
        self.observe('07-light-enter', checks.PREVIEW_RGB)
        self.observe('08-dark-open', checks.PREVIEW_RGB)
        with self.assertRaisesRegex(SystemExit, 'highlight'):
            self.observe('09-dark-highlight', checks.PREVIEW_RGB)
        with self.assertRaisesRegex(SystemExit, 'surface'):
            self.observe('09-dark-highlight', checks.BASE_RGB, highlighted=True)
        self.settings.write_bytes(self.settings.read_bytes() + b' ')
        with self.assertRaisesRegex(SystemExit, 'inactive Dark list changed'):
            self.observe('09-dark-highlight', checks.PREVIEW_RGB, highlighted=True)

    def test_fresh_home_is_required(self):
        with self.assertRaisesRegex(SystemExit, 'fresh home'):
            checks.seed_preview(self.home)

    def test_linux_undrivable_step_blocks_and_failed_observation_fails(self):
        runner = str(Path(__file__).with_name('linux.sh').resolve())
        script = '''source "$1"
wait_until() { shift; "$@"; }
shot() { printf 'screenshot %s\\n' "$1"; }
settings_preview_action() { [[ $1 != "$stop_action" ]]; }
settings_preview_sample() {
    printf 'screenshot %s\\n' "$1"
    [[ $1 != "$stop_observation" ]] || return 1
    printf 'PASS %s\\n' "$1"
}
stop_action=$2 stop_observation=$3
settings_theme_preview
'''
        for action, observation, code, status in (('03-light-highlight', '', 77, 'BLOCKED'),
                                                 ('', '03-light-highlight', 1, 'FAIL'),
                                                 ('', '', 0, 'PASS')):
            result = subprocess.run(['bash', '-c', script, 'preview-test', runner, action, observation],
                                    capture_output=True, text=True, timeout=5)
            with self.subTest(status=status):
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertEqual(sum(line.startswith('screenshot ') for line in result.stdout.splitlines()), 10)
                self.assertIn(status + ' 03-light-highlight', result.stdout)
                if status != 'PASS':
                    self.assertNotIn('PASS 03-light-highlight', result.stdout)
                    self.assertIn('BLOCKED 10-dark-escape', result.stdout)


if __name__ == '__main__':
    unittest.main()
