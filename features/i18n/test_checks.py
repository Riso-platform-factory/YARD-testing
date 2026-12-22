"""Regressions for native localized command-palette search observations."""
import copy
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('i18n_checks', ROOT / 'checks.py')
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


def fixture(system, query):
    dialog, edit, box, item = (('dialog', 'entry', 'list box', 'list item') if system == 'linux'
                               else ('Window', 'Edit', 'List', 'ListItem'))
    return [
        dict(id=0, parent=None, role=dialog, name='Bảng lệnh'),
        dict(id=1, parent=0, role=edit, name='Lệnh', text=query),
        dict(id=2, parent=0, role=box, name=''),
        dict(id=3, parent=2, role=item, name=checks.PALETTE_LABEL, selected=True),
        dict(id=4, parent=2, role=item, name='another command', selected=False),
    ]


class PaletteSearch(unittest.TestCase):
    def test_linux_retries_transitional_tree_and_menu_gap_follows_editor_checks(self):
        native = (ROOT / 'palette-linux.py').read_text()
        self.assertIn('except AssertionError:', native)
        self.assertIn('if time.monotonic() >= deadline:', native)
        self.assertIn('time.sleep(0.15)', native)
        script = (ROOT / 'linux.sh').read_text()
        editor = script[script.index('        i18n-editor)'):script.index('        i18n-toast)', script.index('        i18n-editor)'))]
        for required in ('settings-en phrase eng Settings Language Locale', "a11y name File", "a11y name View", 'i18n_close_clean'):
            self.assertLess(editor.index(required), editor.index('return 77'))
        self.assertIn('GPUI exposes no native application menu on Linux', editor)

    def test_all_queries_require_first_native_selected_result_on_both_adapters(self):
        self.assertEqual(checks.PALETTE_QUERIES, {
            'accents': 'dong cua so', 'reordered': 'SO CUA DONG',
            'action': 'yard::CloseWindow', 'underscore': 'close_window',
        })
        for system in ('linux', 'windows'):
            for query in checks.PALETTE_QUERIES.values():
                with self.subTest(system=system, query=query):
                    checks.palette_search(system, fixture(system, query), query)

    def test_wrong_rank_missing_command_selection_stale_input_and_wrong_scope_fail(self):
        query = checks.PALETTE_QUERIES['action']
        for system in ('linux', 'windows'):
            baseline = fixture(system, query)
            variants = []
            rows = copy.deepcopy(baseline)
            rows[3], rows[4] = rows[4], rows[3]
            variants.append(rows)
            for index, field, value in (
                (3, 'name', 'yard: đóng cửa sổ khác'),
                (3, 'selected', False), (4, 'selected', True),
                (1, 'text', 'previous query'), (3, 'parent', 1),
                (0, 'name', 'some other dialog'),
                (4, 'name', checks.PALETTE_LABEL),
            ):
                rows = copy.deepcopy(baseline)
                rows[index][field] = value
                variants.append(rows)
            variants.append(baseline[:3])
            for rows in variants:
                with self.subTest(system=system, rows=rows), self.assertRaises(AssertionError):
                    checks.palette_search(system, rows, query)

    def test_desktop_drivers_use_all_queries_save_native_trees_and_crop_before_no_matches(self):
        linux = (ROOT / 'linux.sh').read_text()
        windows = (ROOT / 'windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('for phase in accents reordered action underscore', linux)
        self.assertLess(linux.index('palette-linux.py'), linux.index('xdotool type --clearmodifiers zzzyardnomatchzzz'))
        self.assertIn("@('accents', 'reordered', 'action', 'underscore')", windows)
        self.assertIn('palette-search windows $file $Query', windows)
        self.assertIn("$ErrorActionPreference = 'Continue' # A transitional tree", windows)
        self.assertIn('Capture "palette-$Phase" $script:yardWindow $region', windows)
        native = (ROOT / 'palette-linux.py').read_text()
        self.assertIn("output.with_suffix('.json')", native)
        self.assertIn("'-crop'", native)
        self.assertIn('read_atspi_text(node, Atspi)', native)
        self.assertIn('TextPattern', windows)
        self.assertIn('SelectionItemPattern', windows)


if __name__ == '__main__':
    unittest.main()
