"""Keep the menu privacy guard strict while recognizing system-status enums."""
import json
from pathlib import Path
import tempfile
import unittest
from checks import check_trace


class MenuPrivacy(unittest.TestCase):
    def test_inactive_requires_six_production_menus(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            (home / 'logs').mkdir()
            trace = home / 'logs/lifecycle.jsonl'
            for count in (5, 6, 7, 8):
                trace.write_text(json.dumps(dict(kind='group-start', id=1,
                    name='menu-bar-build', fields=dict(menus=count, collapsed=False))) + '\n')
                with self.subTest(menus=count):
                    if count == 6:
                        check_trace(['inactive', str(home)])
                    else:
                        with self.assertRaises(SystemExit):
                            check_trace(['inactive', str(home)])

    def test_menu_drivers_include_help_and_cross_it_before_window(self):
        root = Path(__file__).resolve().parent
        for name in ('linux.sh', 'windows.ps1'):
            text = (root / name).read_text()
            with self.subTest(driver=name):
                self.assertNotIn('menus=7', text)
                self.assertIn('menus=8', text)
                self.assertIn('app-menu-6', text)
                self.assertIn('Trợ giúp', text)
                start = text.index('# 5. Alt+R opens Review')
                end = text.index('Select Next Page', start)
                walk = text[start:end]
                self.assertLess(walk.index('id=app-menu-6'), walk.index('id=app-menu-5'))
                self.assertLess(walk.index('Copy System Information'), walk.index('id=app-menu-4'))

    def test_window_menu_expects_close_tab_and_reopen_closed_tab(self):
        root = Path(__file__).resolve().parent
        linux = (root / 'linux.sh').read_text(encoding='utf-8')
        windows = (root / 'windows.ps1').read_text(encoding='utf-8')
        self.assertIn('["Select Next Page", "Select Previous Page", "Close Tab", "Reopen Closed Tab"]', linux)
        self.assertIn('Select Next Page|Select Previous Page|Close Tab|Reopen Closed Tab', windows)

    def test_only_known_system_enum_value_is_not_a_menu_label(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            logs = home / 'logs'
            logs.mkdir()
            base = dict(kind='line', level='DEBUG', target='yard_shell::system_events',
                        message='read system field', fields=dict(field='network', value='Unavailable'))
            for change in ('none', 'menu', 'message', 'other-field', 'other-target', 'diagnostic'):
                row = json.loads(json.dumps(base))
                diagnostic = ''
                if change == 'menu':
                    row = dict(kind='group-start', id=1, name='menu-open', fields=dict(label='Unavailable'))
                if change == 'message': row['message'] = 'Unavailable'
                if change == 'other-field': row['fields']['label'] = 'Unavailable'
                if change == 'other-target': row['target'] = 'yard_ui::menu'
                if change == 'diagnostic': diagnostic = 'menu label Unavailable'
                (logs / 'lifecycle.jsonl').write_text(json.dumps(row) + '\n')
                (logs / 'yard.log').write_text(diagnostic)
                with self.subTest(change=change):
                    if change == 'none':
                        check_trace(['no-labels', str(home), 'Unavailable'])
                    else:
                        with self.assertRaises(SystemExit):
                            check_trace(['no-labels', str(home), 'Unavailable'])


if __name__ == '__main__':
    unittest.main()

