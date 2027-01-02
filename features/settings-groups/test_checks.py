"""Reject incomplete or contradictory S44 native and completed trace evidence."""
import copy
import importlib.util
import io
import json
import struct
import sys
import zlib
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
from checks import CATALOG, KEYS, check, check_keymap, trace_check, dim_check


def tree(system='linux', locale='en', page='general', phase='page'):
    c = CATALOG[locale]
    roles = ('list box','entry','panel','list item','heading','label','push button') if system == 'linux' else (
        'ControlType.List','ControlType.Edit','ControlType.Group','ControlType.ListItem','ControlType.Text','ControlType.Text','ControlType.Button')
    rows = []
    def add(name, role, parent=None, **values):
        row = dict(id=len(rows), parent=parent, name=name, role=role, selected=False, focused=False, value='')
        row.update(values)
        rows.append(row)
        return row['id']
    sidebar = add(c['sidebar'], roles[0])
    query = 'system' if phase == 'search' else 's44-nomatch-7291' if phase == 'empty' else ''
    add(c['search'], roles[1], sidebar, value=query)
    body = add(c['settings'], 'ControlType.Pane' if system == 'windows' else 'panel')
    rows[sidebar]['parent'] = body
    rows[1]['parent'] = body
    for name, indexes in zip(c['groups'], ((0,1,2,3),(4,5))):
        group = add(name, roles[2], sidebar)
        for i in indexes:
            add(c['pages'][i], roles[3], group, selected=KEYS[i]==page, focused=phase=='keyboard' and KEYS[i]==page)
    if phase == 'search':
        add('Appearance › Theme', roles[2])
        add('Accessibility › Accessibility', roles[2])
    elif phase == 'empty': add(c['empty'], roles[5])
    else:
        i = KEYS.index(page)
        add(c['settings'] + ' › ' + c['pages'][i], roles[5])
        add(c['pages'][i], roles[4])
        add(c['descriptions'][i], roles[5])
        if page == 'appearance':
            for name in c['subgroups'][:2]: add(name, roles[2])
        if phase == 'expanded': add('Color customizations', roles[5])
        if phase in ('collapsed','expanded'): add(c['advanced'], roles[6], expanded=phase=='expanded')
        if phase == 'tab':
            add('Mode', roles[1], body, focused=True)
    return rows


def shortcut_tree(system, locale, phase):
    rows = tree(system, locale, page='shortcuts')
    rows[1]['value'] = 'focus' if phase == 'shortcut-list' else 'focusdown'
    linux = system == 'linux'
    def add(parent, name, role, windows, text=''):
        rows.append(dict(id=len(rows), parent=parent, name=name,
                         role=role if linux else 'ControlType.' + windows,
                         text=text, value='', selected=False, focused=False))
        return len(rows) - 1

    owner = add(None, '', 'list', 'List')
    title = 'yard: focus down'
    row = add(owner, title, 'list item', 'ListItem')
    keys = 'ctrl-J ctrl-G' if phase == 'shortcut-saved' else 'ctrl-K ctrl-down'
    add(row, '' if linux else keys, 'label', 'Text', keys)
    change, restore, capture = (
        ('Change shortcut for ', 'Restore shortcut for ', 'Press the new shortcut')
        if locale == 'en' else ('Thay đổi phím tắt cho ', 'Khôi phục phím tắt cho ', 'Nhấn phím tắt mới')
    )
    add(row, change + title, 'push button', 'Button')
    if phase == 'shortcut-list':
        other = add(owner, 'yard: focus left', 'list item', 'ListItem')
        add(other, 'ctrl-K ctrl-left', 'label', 'Text')
    if phase == 'shortcut-capture':
        add(row, capture, 'status bar', 'StatusBar')
    if phase == 'shortcut-saved':
        add(row, restore + title, 'push button', 'Button')
    return rows


class ShortcutEvidence(unittest.TestCase):
    def test_native_rows_and_translated_controls(self):
        manifest = json.loads(Path(__file__).with_name('feature.json').read_text())
        for system in ('linux', 'windows'):
            for locale in ('en', 'vi'):
                case = 'settings-groups-shortcuts' + ('-vi' if locale == 'vi' else '')
                self.assertIn(case, manifest['cases'][system])
                self.assertEqual(manifest['runner'][case]['value'], '1')
                for phase in ('shortcut-list', 'shortcut-ready', 'shortcut-capture',
                              'shortcut-saved', 'shortcut-restored'):
                    with self.subTest(system=system, locale=locale, phase=phase):
                        rows = shortcut_tree(system, locale, phase)
                        check(rows, phase, locale, 'shortcuts')
                        # A matching label, prompt or button elsewhere is insufficient.
                        rows[-1]['parent'] = None
                        with self.assertRaises(AssertionError):
                            check(rows, phase, locale, 'shortcuts')
                rows = shortcut_tree(system, locale, 'shortcut-saved')
                rows[-3]['parent'] = None
                with self.assertRaises(AssertionError):
                    check(rows, 'shortcut-saved', locale, 'shortcuts')
                rows = shortcut_tree(system, locale, 'shortcut-restored')
                rows[-2].update(name='ctrl-J ctrl-G', text='ctrl-J ctrl-G')
                with self.assertRaises(AssertionError):
                    check(rows, 'shortcut-restored', locale, 'shortcuts')

    def test_keymap_requires_exact_context_action_chord_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = directory / 'home/config/keymap.json'
            path.parent.mkdir(parents=True)
            binding = dict(context='Shell', bindings={'ctrl-j ctrl-g': 'yard::FocusDown'})
            mask = dict(context='Shell', unbind={'ctrl-k ctrl-down': 'yard::FocusDown'})
            saved = [mask, binding]
            path.write_text(json.dumps(saved))
            check_keymap(directory, 'saved')
            for wrong in ([], [mask], [binding], [mask, dict(binding, context='Other')],
                          [mask, dict(binding, bindings={'ctrl-j': 'yard::FocusDown'})],
                          [mask, dict(binding, bindings={'ctrl-j ctrl-g': 'yard::FocusLeft'})]):
                path.write_text(json.dumps(wrong))
                with self.assertRaises(AssertionError):
                    check_keymap(directory, 'saved')
            for wrong in (saved, [mask], [binding], {}, [dict(bindings=None)]):
                path.write_text(json.dumps(wrong))
                with self.assertRaises(AssertionError):
                    check_keymap(directory, 'restored')
            path.write_text('[]')
            check_keymap(directory, 'restored')
            self.assertEqual(json.loads((directory / 'keymap-saved.json').read_text()), saved)
            self.assertEqual(json.loads((directory / 'keymap-restored.json').read_text()), [])
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                check_keymap(directory, 'restored')


class NativeEvidence(unittest.TestCase):
    def test_linux_breadcrumb_uses_text_interface_with_empty_name(self):
        rows=tree()
        breadcrumb=next(r for r in rows if r['name']=='Settings › General')
        breadcrumb.update(name='',value='',text='Settings › General')
        check(rows,'page')
        breadcrumb['text']='Settings › Appearance'
        with self.assertRaises(AssertionError):check(rows,'page')

    def test_unnamed_description_reads_only_static_text(self):
        rows=tree()
        description=next(r for r in rows if r['name']==CATALOG['en']['descriptions'][0])
        description.update(name='',value='',text=CATALOG['en']['descriptions'][0])
        check(rows,'page')
        description.update(text='',value=CATALOG['en']['descriptions'][0])
        with self.assertRaises(AssertionError):check(rows,'page')

    def test_platforms_and_translations(self):
        for system in ('linux','windows'):
            for locale in CATALOG:
                for page in KEYS:
                    for phase in ('page','keyboard','tab'):
                        check(tree(system, locale, page, phase), phase, locale, page)
                for phase in ('collapsed','expanded'):
                    check(tree(system,locale,'appearance',phase),phase,locale,'appearance')
            for phase in ('search','empty'):
                check(tree(system, page='appearance', phase=phase),phase,page='appearance')

    def test_duplicate_page_and_subgroup_heading_disambiguates_accessibility(self):
        for system in ('linux', 'windows'):
            for locale, page in (('en', 'accessibility'), ('en', 'extensions'), ('vi', 'accessibility'), ('vi', 'extensions')):
                rows = tree(system, locale, page, 'keyboard')
                c = CATALOG[locale]
                title = c['pages'][KEYS.index(page)]
                tab_role = 'page tab' if system == 'linux' else 'ControlType.TabItem'
                grp_role = 'panel' if system == 'linux' else 'ControlType.Group'
                hdg_role = 'heading' if system == 'linux' else 'ControlType.Text'
                rows.append(dict(id=len(rows), parent=None, name=title, role=tab_role, selected=False, focused=False, value=''))
                subgroup_id = len(rows)
                rows.append(dict(id=subgroup_id, parent=None, name=title, role=grp_role, selected=False, focused=False, value=''))
                rows.append(dict(id=len(rows), parent=subgroup_id, name=title, role=hdg_role, selected=False, focused=False, value=''))
                with self.subTest(system=system, locale=locale, page=page):
                    check(rows, 'keyboard', locale, page)

    def test_settings_extension_panel_is_not_the_page_body(self):
        for system in ('linux', 'windows'):
            for locale in CATALOG:
                for phase in ('page', 'keyboard', 'tab'):
                    for first in (False, True):
                        rows = tree(system, locale, 'extensions', phase)
                        body = rows[2]
                        extension = dict(id=len(rows), parent=body['id'], name=body['name'],
                                         role=body['role'], selected=False, focused=False, value='')
                        rows.insert(0 if first else len(rows), extension)
                        # Preserve parent links when the decoy precedes the real page panel.
                        ids = {row['id']: i for i, row in enumerate(rows)}
                        for i, row in enumerate(rows):
                            row['id'] = i
                            if row['parent'] is not None:
                                row['parent'] = ids[row['parent']]
                        with self.subTest(system=system, locale=locale, phase=phase, first=first):
                            check(rows, phase, locale, 'extensions')
                            sidebar = next(r for r in rows if r['name'] == CATALOG[locale]['sidebar'])
                            sidebar['parent'] = None
                            with self.assertRaisesRegex(AssertionError, 'Missing or ambiguous native node'):
                                check(rows, phase, locale, 'extensions')

    def test_bad_order_group_selection_and_sidebar_search_fail(self):
        good = tree()
        for kind in ('order','group','selected','search','breadcrumb','description','heading'):
            rows = copy.deepcopy(good)
            if kind == 'order': rows[4]['name'], rows[5]['name'] = rows[5]['name'], rows[4]['name']
            if kind == 'group': rows[5]['parent'] = 8
            if kind == 'selected': rows[5]['selected'] = True
            if kind == 'search': rows[1]['parent'] = 0
            if kind == 'breadcrumb': rows[-3]['name'] = ''
            if kind == 'description': rows[-1]['name'] = ''
            if kind == 'heading': rows[-2]['role'] = 'dialog'
            with self.subTest(kind=kind), self.assertRaises(AssertionError): check(rows,'page')

    def test_search_must_stay_on_settings_page_and_tab_must_enter_page_controls(self):
        for system in ('linux', 'windows'):
            for locale in ('en', 'vi'):
                rows = tree(system, locale)
                rows[1]['parent'] = None
                with self.subTest(system=system, locale=locale), self.assertRaisesRegex(AssertionError, 'outside Settings'):
                    check(rows, 'page', locale)
                rows = tree(system, locale, phase='tab')
                rows[-1]['focused'] = False
                rows[1]['focused'] = True
                with self.subTest(system=system, locale=locale), self.assertRaisesRegex(AssertionError, 'returned to Search'):
                    check(rows, 'tab', locale)

    def test_missing_expansion_search_groups_and_focus_fail(self):
        for phase in ('collapsed','expanded'):
            rows = tree('windows', page='appearance', phase=phase)
            for value in (None, phase!='expanded'):
                rows[-1]['expanded'] = value
                with self.assertRaises(AssertionError): check(rows, phase, page='appearance')
            # Linux AT-SPI 0.19.1 (YARD#85) omits Expandable/Expanded, so expanded=None
            # is accepted by checks.py while Advanced field visibility remains required.
            linux_rows = tree('linux', page='appearance', phase=phase)
            linux_rows[-1]['expanded'] = None
            check(linux_rows, phase, page='appearance')
            for system in ('linux', 'windows'):
                bad_fields = tree(system, page='appearance', phase=phase)
                if phase == 'expanded':
                    bad_fields = [r for r in bad_fields if 'color customizations' not in r['name'].lower()]
                else:
                    bad_fields.append(dict(id=len(bad_fields), parent=None, name='Color customizations',
                                           role='panel' if system == 'linux' else 'ControlType.Group',
                                           selected=False, focused=False, value=''))
                with self.subTest(system=system, phase=phase), self.assertRaises(AssertionError):
                    check(bad_fields, phase, page='appearance')
        rows = tree(page='appearance',phase='search')
        rows[-1]['name'] = 'Theme'
        with self.assertRaises(AssertionError): check(rows,'search',page='appearance')
        for phase in ('keyboard','tab'):
            rows = tree(phase=phase)
            for row in rows: row['focused'] = False
            with self.assertRaises(AssertionError): check(rows,phase)
        rows = tree(phase='tab')
        rows[-1]['parent'] = None
        with self.assertRaises(AssertionError): check(rows,'tab')

    def test_dimming_requires_a_visible_change(self):
        def png(path, value):
            def chunk(kind, data):
                return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
            path.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',10,10,8,2,0,0,0))+
                             chunk(b'IDAT',zlib.compress((b'\0'+bytes([value])*30)*10))+chunk(b'IEND',b''))
        with tempfile.TemporaryDirectory() as tmp:
            before, after = Path(tmp)/'before.png', Path(tmp)/'after.png'
            png(before,200)
            png(after,100)
            dim_check(before,after)
            png(after,200)
            with self.assertRaises(AssertionError): dim_check(before,after)


class TraceEvidence(unittest.TestCase):
    def test_routes_fields_and_privacy_after_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logs = root / 'home/logs'
            logs.mkdir(parents=True)
            path = logs / 'lifecycle.jsonl'
            good = [dict(kind='group-start',id=i,name='settings-page-select',fields=dict(page=page))
                    for i,page in enumerate(('appearance','network'))]
            def write(rows): path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
            write(good)
            trace_check(root)
            non_settings = good + [
                dict(kind='group-start', id=8, name='settings-watch', fields={}),
                dict(kind='group-start', id=9, name='system-events-start', fields=dict(backend='system')),
                dict(kind='group-start', id=10, parent=8, name='theme-apply', fields=dict(mode='system', theme='One Light')),
                dict(kind='line', group=10, target='yard_ui::theme_setting', message='applied', fields={}),
                dict(kind='line', group=9, target='yard_shell::system_events', message='read system field',
                     fields=dict(field='power_source', value='Unavailable')),
                dict(kind='line', group=9, target='yard_ui::a11y_preferences', message='effective preferences',
                     fields=dict(high_contrast=False, text_scale=1.0)),
                dict(kind='group-start', id=11, name='settings-register', fields=dict(section='system_events_tour')),
            ]
            write(non_settings)
            (root / 'stderr.log').write_text(
                '5.521s ▶ [app-startup > app-init > settings-watch > theme-apply{mode=system, theme=One Light}]\n',
                encoding='utf-8',
            )
            trace_check(root)
            (root / 'stderr.log').unlink()
            for bad in (good[:1], [], good+[dict(kind='line',fields=dict(value='private'))],
                        good+[dict(kind='line',target='settings_editor::editor',message='changed',fields=dict(value='private'))],
                        [dict(good[0],level='DEBUG'),good[1]],
                        good+[dict(kind='line',message='s44-nomatch-7291')],
                        good+[dict(kind='group-start',id=20,name='settings-search',fields=dict(filter='system'))],
                        good+[dict(kind='line',group=0,target='yard_settings::sections',message='filtered system',fields={})],
                        good+[dict(kind='line',group=0,target='yard_settings::sections',message='ok',fields=dict(items=['system']))],
                        good+[dict(kind='line',target='settings_editor::editor',message='search',fields=dict(page='system'))],
                        good+[dict(kind='line',group=99,target='settings_editor::editor',message='system',fields={})]):
                write(bad)
                with self.assertRaises(AssertionError): trace_check(root)
            write(good)
            for filename in ('stdout.log','stderr.log','home/logs/yard.log','home/logs/yard.log.old'):
                p = root / filename
                p.write_text('S44-private-value-7291')
                with self.subTest(filename=filename), self.assertRaises(AssertionError): trace_check(root)
                p.unlink()

    def test_windows_settings_groups_checks_visible_area_and_taskbar_failure(self):
        ps = Path(__file__).with_name('windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('Get-PointerTargetVisibility $Node $script:yardHandle', ps)
        self.assertIn('Assert-PointerTargetVisible $node $script:yardHandle $Name', ps)
        self.assertIn('Focused Advanced button not scrolled into view (settings-groups.md:70)', ps)
        self.assertIn('under the taskbar', ps)
        self.assertIn("@('General','Appearance','Accessibility','Shortcuts','Network','Extensions')", ps)
        self.assertIn("@('Chung','Giao diện','Trợ năng','Phím tắt','Mạng','Tiện ích mở rộng')", ps)
        self.assertIn("@('general','appearance','accessibility','shortcuts','network','extensions')", ps)
        self.assertIn('foreach ($i in 1..5)', ps)
        self.assertIn('foreach ($i in 4..0)', ps)


class DriverAndReport(unittest.TestCase):
    def load_driver(self):
        atspi = SimpleNamespace(init=lambda: None)
        repository = SimpleNamespace(Atspi=atspi, GLib=SimpleNamespace(Error=RuntimeError))
        gi = SimpleNamespace(require_version=lambda *_: None, repository=repository)
        with patch.dict(sys.modules, {'gi': gi, 'gi.repository': repository}):
            spec = importlib.util.spec_from_file_location('settings_groups_atspi', Path(__file__).with_name('linux-atspi.py'))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        return mod

    def with_bounds(self, rows, advanced_bounds=(292, 500, 91, 22)):
        for row in rows:
            if row['name'] in ('Advanced', 'Nâng cao') and row['role'] == 'push button':
                row['bounds'] = list(advanced_bounds)
            else:
                row['bounds'] = [40, 120 + row['id'] * 24, 200, 22]
        return rows

    def test_vi_keyboard_a11y_starts_on_appearance_then_walks_vietnamese_pages(self):
        driver = self.load_driver()
        state = dict(page='appearance', phase='page')

        def make_snap(_pid):
            return self.with_bounds(tree('linux', 'vi', state['page'], state['phase']))

        def fake_command(*args):
            if args[:2] == ('xdotool', 'mousemove'):
                state.update(page='general', phase='keyboard')
            elif args[:2] == ('xdotool', 'key'):
                keys = args[3:]
                if keys == ('Down',):
                    state.update(page=KEYS[KEYS.index(state['page']) + 1], phase='keyboard')
                elif keys == ('Up',):
                    state.update(page=KEYS[KEYS.index(state['page']) - 1], phase='keyboard')
                elif keys == ('Down', 'Return'):
                    state.update(page='appearance', phase='keyboard')
                elif keys == ('Tab',):
                    state.update(phase='tab')

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(driver, 'snapshot', side_effect=make_snap), \
                 patch.object(driver, 'window_box', return_value=('1', 0, 0, 1280, 900)), \
                 patch.object(driver, 'command', side_effect=fake_command), \
                 patch.object(driver.time, 'sleep'):
                code = driver.run(123, tmp, 'settings-groups-keyboard-a11y', 'vi')
            self.assertEqual(code, 0)
            self.assertTrue((Path(tmp) / 'vi-0-page-appearance-atspi.json').is_file())
            self.assertTrue((Path(tmp) / 'vi-1-keyboard-general-atspi.json').is_file())
            self.assertTrue((Path(tmp) / 'vi-13-tab-appearance-atspi.json').is_file())

    def run_advanced(self, expanded_values=(None, None, None), advanced_bounds=(292, 500, 91, 22), win_size=(1280, 900)):
        driver = self.load_driver()
        state = dict(page='general', phase='page', adv_focused=False, exp_idx=0)
        events = []

        def make_snap(_pid):
            rows = self.with_bounds(tree('linux', 'en', state['page'], state['phase']), advanced_bounds=advanced_bounds)
            if state['phase'] in ('collapsed', 'expanded'):
                adv = next(r for r in rows if r['name'] == 'Advanced' and r['role'] == 'push button')
                adv['expanded'] = expanded_values[min(state['exp_idx'], len(expanded_values) - 1)]
                adv['focused'] = state['adv_focused']
            return rows

        def fake_command(*args):
            events.append(args)
            if args[:2] == ('xdotool', 'mousemove'):
                if state['page'] == 'general':
                    state.update(page='appearance', phase='collapsed', exp_idx=0)
                else:
                    state.update(phase='collapsed', exp_idx=2, adv_focused=True)
            elif args[:2] == ('xdotool', 'key'):
                keys = args[3:]
                if keys == ('Tab',):
                    state['adv_focused'] = True
                elif keys == ('Return',):
                    state.update(phase='expanded', exp_idx=1)

        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf), \
                 patch.object(driver, 'snapshot', side_effect=make_snap), \
                 patch.object(driver, 'window_box', return_value=('1', 0, 0, win_size[0], win_size[1])), \
                 patch.object(driver, 'command', side_effect=fake_command), \
                 patch.object(driver.time, 'sleep'):
                code = driver.run(123, tmp, 'settings-groups-advanced', 'en')
            result_path = Path(tmp) / 'settings-groups-advanced-result.json'
            result = json.loads(result_path.read_text(encoding='utf-8')) if result_path.is_file() else None
            return code, result, buf.getvalue(), events

    def test_linux_advanced_records_yard85_and_blocks_when_expanded_state_unavailable(self):
        code, result, stdout, events = self.run_advanced(expanded_values=(None, None, None))
        self.assertEqual(code, 77)
        self.assertEqual(result['known_defects'], ['YARD#85'])
        self.assertEqual(result['unavailable_states'], ['Expandable', 'Expanded'])
        self.assertFalse(result['expandable_state_available'])
        self.assertFalse(result['expanded_state_verified'])
        self.assertTrue(result['keyboard_reachable'])
        self.assertTrue(result['focused_in_view'])
        self.assertTrue(result['fields_verified'])
        self.assertIn('Known issue YARD#85:', stdout)
        self.assertIn(('xdotool', 'key', '--clearmodifiers', 'ctrl+w'), events)

    def test_linux_advanced_passes_when_expanded_state_available_and_fails_when_wrong(self):
        code, result, _, _ = self.run_advanced(expanded_values=(False, True, False))
        self.assertEqual(code, 0)
        self.assertEqual(result['known_defects'], [])
        self.assertTrue(result['expanded_state_verified'])
        with self.assertRaisesRegex(AssertionError, 'Advanced expanded state wrong or unavailable'):
            self.run_advanced(expanded_values=(False, False, False))

    def test_linux_advanced_fails_when_focused_button_not_scrolled_into_view(self):
        with self.assertRaisesRegex(AssertionError, r'Focused Advanced button not scrolled into view \(settings-groups\.md:70\)'):
            self.run_advanced(advanced_bounds=(292, 900, 91, 22), win_size=(1024, 768))

    def test_report_preserves_yard85_blocked_and_keeps_failures(self):
        spec = importlib.util.spec_from_file_location('settings_groups_report', Path(__file__).with_name('report.py'))
        report_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report_module)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_dir = root / 'settings-groups-advanced'
            case_dir.mkdir()
            (case_dir / 'checks.txt').write_text(
                'Known issue YARD#85: AT-SPI Advanced exposes no Expandable/Expanded state.\n'
                'OS observation [settings-groups-advanced] Fields matched; AT-SPI expanded state verified=False.\n',
                encoding='utf-8',
            )
            (case_dir / 'settings-groups-advanced-result.json').write_text('{"known_defects":["YARD#85"]}\n', encoding='utf-8')
            for status in ('BLOCKED', 'FAIL'):
                report = SimpleNamespace(ROOT=root, read_case=lambda name, _: dict(
                    case=name, status=status, detail='', evidence=[]))
                row = report_module.rows(report, dict(cases={'linux': ['settings-groups-advanced']}), 'linux')[0]
                self.assertEqual(row['status'], status)
                self.assertIn('Known issue YARD#85:', row['detail'])
                self.assertIn('settings-groups-advanced/settings-groups-advanced-result.json', row['evidence'])


if __name__ == '__main__': unittest.main()
