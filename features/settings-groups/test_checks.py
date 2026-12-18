"""Reject incomplete or contradictory S44 native and completed trace evidence."""
import copy
import json
import struct
import zlib
from pathlib import Path
import tempfile
import unittest
from checks import CATALOG, KEYS, check, trace_check, dim_check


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
    for name, indexes in zip(c['groups'], ((0,1,2),(3,4))):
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
            body = add(c['settings'], 'ControlType.Pane' if system == 'windows' else 'panel')
            add('Mode', roles[1], body, focused=True)
    return rows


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

    def test_bad_order_group_selection_and_sidebar_search_fail(self):
        good = tree()
        for kind in ('order','group','selected','search','breadcrumb','description','heading'):
            rows = copy.deepcopy(good)
            if kind == 'order': rows[3]['name'], rows[4]['name'] = rows[4]['name'], rows[3]['name']
            if kind == 'group': rows[4]['parent'] = 6
            if kind == 'selected': rows[4]['selected'] = True
            if kind == 'search': rows[1]['parent'] = None
            if kind == 'breadcrumb': rows[-3]['name'] = ''
            if kind == 'description': rows[-1]['name'] = ''
            if kind == 'heading': rows[-2]['role'] = 'dialog'
            with self.subTest(kind=kind), self.assertRaises(AssertionError): check(rows,'page')

    def test_missing_expansion_search_groups_and_focus_fail(self):
        for phase in ('collapsed','expanded'):
            rows = tree(page='appearance',phase=phase)
            for value in (None,phase!='expanded'):
                rows[-1]['expanded'] = value
                with self.assertRaises(AssertionError): check(rows,phase,page='appearance')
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
                dict(kind='group-start', id=9, name='system-events-start', fields=dict(backend='system')),
                dict(kind='line', group=9, target='yard_shell::system_events', message='read system field',
                     fields=dict(field='power_source', value='Unavailable')),
                dict(kind='line', group=9, target='yard_ui::a11y_preferences', message='effective preferences',
                     fields=dict(high_contrast=False, text_scale=1.0)),
            ]
            write(non_settings)
            trace_check(root)
            for bad in (good[:1], [], good+[dict(kind='line',fields=dict(value='private'))],
                        good+[dict(kind='line',target='settings_editor::editor',message='changed',fields=dict(value='private'))],
                        [dict(good[0],level='DEBUG'),good[1]],
                        good+[dict(kind='line',message='s44-nomatch-7291')],
                        good+[dict(kind='line',target='settings_editor::editor',message='search',fields=dict(page='system'))]):
                write(bad)
                with self.assertRaises(AssertionError): trace_check(root)
            write(good)
            for filename in ('stdout.log','stderr.log','home/logs/yard.log','home/logs/yard.log.old'):
                p = root / filename
                p.write_text('S44-private-value-7291')
                with self.subTest(filename=filename), self.assertRaises(AssertionError): trace_check(root)
                p.unlink()


if __name__ == '__main__': unittest.main()
