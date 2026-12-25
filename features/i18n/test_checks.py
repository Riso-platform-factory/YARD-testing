"""Regressions for native localized command-palette search observations."""
import copy
import importlib.util
from pathlib import Path
import unittest
import ast
from types import SimpleNamespace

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
    def test_stale_native_node_skips_subtree_and_keeps_live_sibling(self):
        import sys
        sys.path.insert(0, str(ROOT.parents[1] / 'scripts'))
        from atspi_walk import skip_stale_node
        class GError(Exception): pass
        class Node:
            def __init__(self, name, children=(), stale=False):
                self.name, self.children, self.stale = name, children, stale
            def get_role_name(self):
                if self.stale: raise GError('node disappeared')
                return 'label'
            def get_name(self): return self.name
            def get_process_id(self): return 123
            def get_state_set(self): return SimpleNamespace(contains=lambda _: False)
            def get_child_count(self): return len(self.children)
            def get_child_at_index(self, index): return self.children[index]
        root = Node('root', [Node('stale', [Node('must skip')], True), Node('live')])
        desktop = Node('desktop', [root])
        namespace = dict(skip_stale_node=lambda fn: skip_stale_node(fn, GError),
                         Atspi=SimpleNamespace(get_desktop=lambda _: desktop, StateType=SimpleNamespace(SELECTED=1)))
        tree = ast.parse((ROOT/'palette-linux.py').read_text())
        observe = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'observe')
        exec(compile(ast.Module(body=[observe],type_ignores=[]), 'palette-linux.py', 'exec'), namespace)
        self.assertEqual([r['name'] for r in namespace['observe'](123)], ['root','live'])
        root.children[0].stale = False
        self.assertEqual([r['name'] for r in namespace['observe'](123)], ['root','stale','must skip','live'])
        def wrong_error(node): raise ValueError('must not swallow unrelated failures')
        with self.assertRaises(ValueError): skip_stale_node(wrong_error,GError)(root)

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

    def test_verify_after_click_waits_for_post_click_trace_and_settings_file(self):
        import json
        import os
        import sys
        import tempfile
        from unittest.mock import patch

        linux = (ROOT / 'linux.sh').read_text(encoding='utf-8')
        windows = (ROOT / 'windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('--after-line "$after"', linux)
        self.assertIn('wait_until 8 i18n_check verify "$home" vi', linux)
        self.assertIn('wait_until 8 i18n_check verify "$home" en', linux)
        self.assertIn('wait_until 8 i18n_check verify "$home" system', linux)
        self.assertNotIn('\n    i18n_check verify ', linux)
        self.assertNotIn('\n        i18n_check verify ', linux)
        self.assertNotIn('\n            i18n_check verify ', linux)
        self.assertIn('i18n_locale en setting "$mark"', linux)
        self.assertIn('i18n_locale en system "$mark"', linux)
        self.assertIn('i18n_locale vi setting "$mark"', linux)
        self.assertIn('trace settings-editor-change --after-line "$mark"', linux)

        self.assertIn('--after-line $AfterLine', windows)
        self.assertIn('Wait-I18nVerify $homePath vi', windows)
        self.assertIn('Wait-I18nVerify $homePath en', windows)
        self.assertIn('Wait-I18nVerify $homePath system', windows)
        self.assertNotIn('Invoke-I18nCheck verify ', windows)
        self.assertIn('Trace-I18nLocale en setting $mark', windows)
        self.assertIn('Trace-I18nLocale en system $mark', windows)
        self.assertIn('Trace-I18nLocale vi setting $mark', windows)
        self.assertIn('Trace settings-editor-change --after-line $mark', windows)

        scripts_dir = str(ROOT.parents[1] / 'scripts')
        sys.path.insert(0, scripts_dir)
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {'RESULTS': tmp}):
                import importlib
                results_mod = importlib.import_module('results')
                home = Path(tmp) / 'home'
                logs = home / 'logs'
                logs.mkdir(parents=True)
                lifecycle = logs / 'lifecycle.jsonl'
                startup = [
                    dict(kind='group-start', id=1, name='locale-apply', fields=dict(source='setting', status='matched')),
                    dict(kind='line', group=1, level='DEBUG', message='applied', fields={}),
                ]
                lifecycle.write_text(''.join(json.dumps(r) + '\n' for r in startup), encoding='utf-8')
                args = SimpleNamespace(
                    directory=tmp, home=home, group='locale-apply',
                    message='applied', level='DEBUG', minimum=1, after_line=2,
                    timeout=0, field=['status=matched', 'source=setting'],
                    event_field=[], path=[],
                )
                with self.assertRaisesRegex(SystemExit, 'found 0'):
                    results_mod.check_trace(args)
                after_click = startup + [
                    dict(kind='group-start', id=2, name='locale-apply', fields=dict(source='setting', status='matched')),
                    dict(kind='line', group=2, level='DEBUG', message='applied', fields={}),
                ]
                lifecycle.write_text(''.join(json.dumps(r) + '\n' for r in after_click), encoding='utf-8')
                results_mod.check_trace(args)
                # Event emitted after the mark inside a span started before the mark still counts.
                late_line = startup + [
                    dict(kind='line', group=1, level='DEBUG', message='applied', fields={}),
                ]
                lifecycle.write_text(''.join(json.dumps(r) + '\n' for r in late_line), encoding='utf-8')
                results_mod.check_trace(args)


if __name__ == '__main__':
    unittest.main()
