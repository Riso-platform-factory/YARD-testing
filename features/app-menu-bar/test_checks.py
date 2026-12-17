"""Keep the menu privacy guard strict while recognizing system-status enums."""
import json
from pathlib import Path
import tempfile
import unittest
from checks import check_trace


class MenuPrivacy(unittest.TestCase):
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

