"""Negative evidence tests for Linux and Windows page-tab runners."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from checks import check, trace_check, NAMES


def tree(locale='en', phase='settings', system='linux'):
    pages, settings, close, search = NAMES[locale]
    roles = (('page tab list', 'page tab', 'push button', 'panel', 'entry')
             if system == 'linux' else ('ControlType.Tab', 'ControlType.TabItem',
                 'ControlType.Button', 'ControlType.Pane', 'ControlType.Edit'))
    rows = []
    def add(name, role, parent=None, selected=False, focused=False):
        rows.append(dict(id=len(rows), parent=parent, name=name, role=role,
                         selected=selected, focused=focused))
    add(pages, roles[0])
    active = phase in ('settings', 'escaped')
    add('yard', roles[1], 0)
    add('Accessibility', roles[1], 0, selected=not active)
    add('Close Accessibility', roles[2], 2)
    if phase in ('settings', 'escaped', 'root-open'):
        add(settings, roles[1], 0, selected=active)
        add(close, roles[2], 4)
    if active:
        add(settings, roles[3])
        add(search, roles[4], focused=True)
        add('Settings › General' if locale == 'en' else 'Cài đặt › Chung', 'label')
    else:
        add('Name', roles[4], focused=True)
    return rows


class NativeEvidence(unittest.TestCase):
    def test_linux_breadcrumb_text_interface(self):
        rows=tree()
        crumb=next(r for r in rows if r['name']=='Settings › General')
        crumb.update(name='',value='',text='Settings › General')
        check(rows,'settings')
        crumb['text']=''
        crumb['value']='Settings › General'
        with self.assertRaises(AssertionError):check(rows,'settings')

    def test_all_phases_and_locales_on_both_systems(self):
        for system in ('linux', 'windows'):
            for locale in NAMES:
                for phase in ('root', 'settings', 'escaped', 'root-open', 'returned'):
                    with self.subTest(system=system, locale=locale, phase=phase):
                        check(tree(locale, phase, system), phase, locale)

    def test_rejects_missing_list_wrong_ancestry_selection_labels_close_and_focus(self):
        good = tree()
        for change in ('list', 'ancestry', 'selected', 'name', 'close', 'body', 'focus', 'duplicate', 'root-close', 'standalone-close'):
            bad = copy.deepcopy(good)
            if change == 'list': bad[0]['name'] = ''
            if change == 'ancestry': bad[4]['parent'] = None
            if change == 'selected': bad[1]['selected'] = True
            if change == 'name': bad[4]['name'] = 'wrong'
            if change == 'close': bad[5]['name'] = 'Close'
            if change == 'body': bad[6]['role'] = 'dialog'
            if change == 'focus': bad[7]['focused'] = False
            if change == 'duplicate': bad.append(dict(bad[4], id=len(bad)))
            if change == 'standalone-close': bad.append(dict(bad[5], id=len(bad), parent=6, name='Close'))
            if change == 'root-close': bad.append(dict(bad[5], id=len(bad), parent=1))
            with self.subTest(change=change), self.assertRaises(AssertionError):
                check(bad, 'settings')

    def test_window_caption_close_is_allowed_but_body_close_is_not(self):
        for system in ('linux', 'windows'):
            rows = tree(system=system)
            rows.append(dict(id=len(rows), parent=None, name='Close', role=rows[5]['role'],
                             focused=False, selected=False))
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
                          fields=dict(page='settings_editor.settings' if via=='open' else 'root', via=via))
                     for i, via in enumerate(('open', 'key', 'close'))]
        self.rows += [dict(kind='group-start', id=3, name='page-close', fields=dict(page='root', via='key')),
                      dict(kind='line', group=3, level='INFO', message='refused',
                           fields=dict(reason='the root cannot be closed'))]

    def write(self, rows):
        self.path.write_text(''.join(json.dumps(r) + '\n' for r in rows))

    def test_routes_info_refusal_error_and_title_privacy(self):
        self.write(self.rows)
        trace_check(self.root)
        for change in ('key', 'open', 'close', 'refusal', 'error', 'group', 'title', 'root-title'):
            rows = copy.deepcopy(self.rows)
            if change in ('key', 'open', 'close'):
                rows = [r for r in rows if r.get('fields', {}).get('via') != change]
            if change == 'refusal': rows[-1]['level'] = 'WARN'
            if change == 'error': rows.append(dict(kind='line', group=3, level='ERROR', message='bad'))
            if change == 'group': rows[-1]['group'] = 0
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
            dict(kind='line', level='ERROR', target='gpui_linux::linux::x11::client',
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

