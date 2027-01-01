"""Negative evidence tests for Linux and Windows page-tab runners."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from checks import check, trace_check, NAMES


def tree(locale='en', phase='settings', system='linux'):
    pages, settings, close, search, title_bar_name, hint = NAMES[locale]
    roles = (('page tab list', 'page tab', 'push button', 'panel', 'entry', 'label')
             if system == 'linux' else ('ControlType.Tab', 'ControlType.TabItem',
                 'ControlType.Button', 'ControlType.Pane', 'ControlType.Edit', 'ControlType.Text'))
    group_role = 'panel' if system == 'linux' else 'ControlType.Group'
    rows = []
    def add(name, role, parent=None, selected=False, focused=False, text=''):
        rows.append(dict(id=len(rows), parent=parent, name=name, role=role,
                         selected=selected, focused=focused, text=text))
        return len(rows) - 1
    title_bar = add(title_bar_name, group_role)
    if phase == 'tour-closed':
        add('yard', roles[5], title_bar)
        add(hint, roles[5])
        return rows
    tab_list = add(pages, roles[0], title_bar)
    active = phase in ('settings', 'escaped')
    tour_tab = add('Accessibility', roles[1], tab_list, selected=not active)
    close_tour = 'Close Accessibility' if locale == 'en' else 'Đóng Accessibility'
    add(close_tour, roles[2], tour_tab)
    if phase in ('settings', 'escaped', 'root-open'):
        settings_tab = add(settings, roles[1], tab_list, selected=active)
        add(close, roles[2], settings_tab)
    if active:
        body = add(settings, roles[3])
        add(search, roles[4], body, focused=True)
        add('Settings › General' if locale == 'en' else 'Cài đặt › Chung', roles[5], body)
    else:
        add('Name', roles[4], focused=True)
    return rows


class NativeEvidence(unittest.TestCase):
    def test_linux_breadcrumb_text_interface(self):
        rows = tree()
        crumb = next(r for r in rows if r['name'] == 'Settings › General')
        crumb.update(name='', value='', text='Settings › General')
        check(rows, 'settings')
        crumb['text'] = ''
        crumb['value'] = 'Settings › General'
        with self.assertRaises(AssertionError):
            check(rows, 'settings')

    def test_all_phases_and_locales_on_both_systems(self):
        for system in ('linux', 'windows'):
            for locale in NAMES:
                for phase in ('root', 'settings', 'escaped', 'root-open', 'returned', 'tour-closed'):
                    with self.subTest(system=system, locale=locale, phase=phase):
                        check(tree(locale, phase, system), phase, locale)

    def test_tour_closed_requires_plain_title_hint_and_no_pages_list(self):
        for system in ('linux', 'windows'):
            good = tree(phase='tour-closed', system=system)
            check(good, 'tour-closed')
            if system == 'linux':
                atspi = copy.deepcopy(good)
                atspi[1].update(name='', text='yard')
                atspi[2].update(name='', text=NAMES['en'][5])
                check(atspi, 'tour-closed')
            for change in ('pages-list', 'title-missing', 'title-outside-bar', 'hint-missing', 'root-tab'):
                bad = copy.deepcopy(good)
                if change == 'pages-list':
                    bad.append(dict(id=len(bad), parent=0, name='Pages',
                                    role='page tab list' if system == 'linux' else 'ControlType.Tab',
                                    selected=False, focused=False, text=''))
                elif change == 'title-missing':
                    bad[1]['name'] = ''
                elif change == 'title-outside-bar':
                    bad[1]['parent'] = None
                elif change == 'hint-missing':
                    bad[2]['name'] = ''
                elif change == 'root-tab':
                    bad.append(dict(id=len(bad), parent=0, name='yard',
                                    role='page tab' if system == 'linux' else 'ControlType.TabItem',
                                    selected=True, focused=False, text=''))
                with self.subTest(system=system, change=change), self.assertRaises(AssertionError):
                    check(bad, 'tour-closed')

    def test_rejects_missing_list_wrong_ancestry_selection_labels_close_and_focus(self):
        good = tree()
        for change in ('list', 'ancestry', 'selected', 'name', 'close', 'body', 'focus',
                       'duplicate', 'root-tab', 'title-shown', 'standalone-close'):
            bad = copy.deepcopy(good)
            if change == 'list': bad[1]['name'] = ''
            if change == 'ancestry': bad[4]['parent'] = None
            if change == 'selected': bad[2]['selected'] = True
            if change == 'name': bad[4]['name'] = 'wrong'
            if change == 'close': bad[5]['name'] = 'Close'
            if change == 'body': bad[6]['role'] = 'dialog'
            if change == 'focus': bad[7]['focused'] = False
            if change == 'duplicate': bad.append(dict(bad[4], id=len(bad)))
            if change == 'root-tab':
                bad.insert(2, dict(id=len(bad), parent=1, name='yard', role=bad[2]['role'],
                                   selected=False, focused=False, text=''))
            if change == 'title-shown':
                bad.append(dict(id=len(bad), parent=0, name='yard', role='label',
                                selected=False, focused=False, text=''))
            if change == 'standalone-close':
                bad.append(dict(bad[5], id=len(bad), parent=6, name='Close'))
            with self.subTest(change=change), self.assertRaises(AssertionError):
                check(bad, 'settings')

    def test_window_caption_close_is_allowed_but_body_close_is_not(self):
        for system in ('linux', 'windows'):
            rows = tree(system=system)
            rows.append(dict(id=len(rows), parent=None, name='Close', role=rows[5]['role'],
                             focused=False, selected=False, text=''))
            check(rows, 'settings')
            rows[-1]['parent'] = 6
            with self.assertRaises(AssertionError):
                check(rows, 'settings')

    def test_escape_cannot_pass_after_settings_closed_and_root_requires_focus(self):
        with self.assertRaises(AssertionError): check(tree(phase='returned'), 'escaped')
        bad = tree(phase='returned')
        bad[-1]['focused'] = False
        with self.assertRaises(AssertionError): check(bad, 'returned')
        with self.assertRaises(AssertionError): check(tree(), 'returned')
        with self.assertRaises(AssertionError): check(tree('en'), 'settings', 'vi')


class TraceEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'home/logs').mkdir(parents=True)
        self.path = self.root / 'home/logs/lifecycle.jsonl'
        self.rows = [dict(kind='group-start', id=i, name='page-select',
                          fields=dict(page='settings_editor.settings' if via=='open' else 'tour:a11y_tour', via=via))
                     for i, via in enumerate(('open', 'key', 'close'))]
        self.rows += [dict(kind='group-start', id=3, name='page-close', fields=dict(page='tour:a11y_tour', via='key')),
                      dict(kind='line', group=3, level='DEBUG', message='root shown', fields={}),
                      dict(kind='group-start', id=4, name='window', fields=dict(id=1)),
                      dict(kind='line', group=4, level='INFO', target='yard_shell::shell::tab_close',
                           message='no focused tabs container', fields={})]

    def write(self, rows):
        self.path.write_text(''.join(json.dumps(r) + '\n' for r in rows))

    def test_routes_info_refusal_error_and_title_privacy(self):
        self.write(self.rows)
        trace_check(self.root)
        for change in ('key', 'open', 'close', 'root-shown', 'refusal', 'target', 'error', 'title', 'root-title'):
            rows = copy.deepcopy(self.rows)
            if change in ('key', 'open', 'close'):
                rows = [r for r in rows if r.get('fields', {}).get('via') != change]
            if change == 'root-shown':
                rows = [r for r in rows if r.get('message') != 'root shown']
            if change == 'refusal': rows[-1]['level'] = 'WARN'
            if change == 'target': rows[-1]['target'] = 'yard_shell::shell::pages'
            if change == 'error': rows.append(dict(kind='line', group=3, level='ERROR', message='bad'))
            if change == 'title': rows[0]['fields']['title'] = 'private'
            if change == 'root-title': rows[-1]['fields']['label'] = 'yard'
            self.write(rows)
            with self.subTest(change=change), self.assertRaises(AssertionError): trace_check(self.root)

    def test_product_metadata_and_unrelated_errors_use_shared_diagnostic_policy(self):
        rows = self.rows + [
            dict(kind='line', level='INFO', target='yard_log::diagnostic_log',
                 message='yard 0.1.0 (vn.risotech.yard) starting', fields={}),
            dict(kind='line', level='DEBUG', target='yard_app::startup',
                 message='app identity set', fields=dict(name='yard', identifier='vn.risotech.yard')),
            dict(kind='line', level='DEBUG', target='yard_shell::shell',
                 message='action handled', fields=dict(extension='yard')),
            dict(kind='line', level='DEBUG', target='yard_layout::tree',
                 message='root placed', fields=dict(node='window', component='yard.window', extension='yard')),
            dict(kind='line', level='DEBUG', target='yard_layout::tree',
                 message='node placed', fields=dict(node='body', component='yard.body', extension='yard')),
            dict(kind='line', level='DEBUG', target='yard_shell::shell',
                 message='action handled', fields=dict(extension='tour_list', action='tour_list::OpenSettingsEditorTour')),
            dict(kind='line', level='DEBUG', target='yard_shell::shell',
                 message='action handled', fields=dict(extension='tour_list', action='tour_list::OpenSettingsTour')),
            dict(kind='line', level='ERROR', target='gpui_platform_linux::linux::x11::client',
                 message='Found no xinput mouse pointers.', fields={})]
        self.write(rows)
        (self.root / 'stderr.log').write_text(
            'task_name=org.freedesktop.portal.Settings proxy caching\n'
            'action=tour_list::OpenSettingsEditorTour action=tour_list::OpenSettingsTour'
        )
        trace_check(self.root)
        rows[-1]['group'] = 3
        self.write(rows)
        with self.assertRaises(AssertionError):
            trace_check(self.root)
        rows[-1].pop('group')
        rows[-5]['group'] = 3
        self.write(rows)
        with self.assertRaises(AssertionError):
            trace_check(self.root)
        rows[-5].pop('group')
        rows[-6]['group'] = 3
        self.write(rows)
        with self.assertRaises(AssertionError):
            trace_check(self.root)

    def test_all_finished_streams_are_scanned(self):
        self.write(self.rows)
        for filename in ('stdout.log', 'stderr.log', 'home/logs/yard.log', 'home/logs/yard.log.old'):
            p = self.root / filename
            p.write_text('Settings')
            with self.subTest(filename=filename), self.assertRaises(AssertionError): trace_check(self.root)
            p.unlink()


if __name__ == '__main__':
    unittest.main()

