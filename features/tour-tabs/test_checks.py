"""Negative native and trace evidence tests for both S45/S47 adapters."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from checks import CATALOG, TITLE_BAR, list_check, tabs_check, case_check, trace_check, fold
from plan import plan


def tree(system='linux', locale='en', query=''):
    labels = CATALOG['labels'][locale]
    rows = []
    roles = (('list', 'entry', 'grouping', 'list item', 'label', 'push button')
             if system == 'linux' else
             ('ControlType.List', 'ControlType.Edit', 'ControlType.Group', 'ControlType.ListItem',
              'ControlType.Text', 'ControlType.Button'))
    def add(name, role, parent=None, **kw):
        row = dict(id=len(rows), parent=parent, name=name, role=role, value='',
                   selected=False, focused=False, description='', text='', bounds=None)
        row.update(kw)
        rows.append(row)
        return row['id']
    title_bar = add(TITLE_BAR[locale], roles[2], bounds=[0, 0, 1024, 32])
    add('yard', roles[4], title_bar)
    add(labels['title'], roles[5], selected=True, bounds=[8, 40, 24, 24])
    sidebar = add(labels['title'], roles[2], bounds=[48, 32, 256, 700])
    add(labels['search'], roles[1], sidebar, value=query, bounds=[56, 40, 240, 32])
    root = add(labels['title'], roles[0], sidebar, bounds=[56, 84, 240, 640])
    matches = [t for t in CATALOG['tours'] if fold(query) in fold(t['title']) or fold(query) in fold(t['description'])]
    y = 100
    for g in CATALOG['groups']:
        tours = sorted((t for t in matches if t['group'] == g), key=lambda t: t['title'])
        if not tours:
            continue
        group = add(labels['group.' + g], roles[2], root)
        for t in tours:
            item = add(t['title'], roles[3], group, description=t['description'], bounds=[56, y, 240, 44])
            y += 48
            add(t['title'], roles[4], item)
            add(t['description'], roles[4], item)
            if t['own'] or t['system']:
                add(labels['own_window'] if t['own'] else labels['uses_system'], roles[4], item)
    if not matches:
        add(labels['empty'], roles[4], root)
    add(labels['hint'], roles[4])
    return rows


class NativeEvidence(unittest.TestCase):
    def test_static_tag_text_is_read_without_an_accessible_name(self):
        rows = tree()
        for row in rows:
            if row['role'] == 'label':
                row['text'], row['name'] = row['name'], ''
        list_check(rows)
        tag = next(row for row in rows if row.get('text') == 'Own window')
        tag.update(text='', value='Own window')
        with self.assertRaises(AssertionError):
            list_check(rows)

    def test_groups_order_description_tags_locales_and_search(self):
        for system in ('linux', 'windows'):
            for locale in ('en', 'vi'):
                for query in ('', 'cÁCHE', 's45-nomatch-7291', 'ACCESSIBILITY'):
                    list_check(tree(system, locale, query), locale, query)

    def test_missing_or_wrong_native_evidence_fails(self):
        for system in ('linux', 'windows'):
            for mutation in ('group', 'title', 'description', 'ancestry', 'query',
                             'sidebar-ancestry', 'row-outside-sidebar', 'row-narrow',
                             'missing-hint', 'missing-title', 'pages-present', 'selected-row'):
                rows = tree(system)
                item = next(r for r in rows if r['name'] == 'Layout' and r['description'])
                if mutation == 'group':
                    next(r for r in rows if r['name'] == 'Window and layout')['name'] = 'Wrong'
                if mutation == 'title':
                    item['name'] = 'Translated title'
                if mutation == 'description':
                    item['description'] = ''
                if mutation == 'ancestry':
                    item['parent'] = next(r['id'] for r in rows if r['role'] in ('list', 'ControlType.List'))
                if mutation == 'query':
                    next(r for r in rows if r['name'] == 'Search tours')['value'] = 'wrong'
                if mutation == 'sidebar-ancestry':
                    next(r for r in rows if r['role'] in ('list', 'ControlType.List'))['parent'] = None
                if mutation == 'row-outside-sidebar':
                    item['bounds'] = [320, 100, 240, 44]
                if mutation == 'row-narrow':
                    item['bounds'] = [56, 100, 80, 44]
                if mutation == 'missing-hint':
                    rows[-1]['name'] = ''
                if mutation == 'missing-title':
                    rows[1]['name'] = ''
                if mutation == 'pages-present':
                    rows.append(dict(id=len(rows), parent=0, name='Pages',
                                     role='page tab list' if system == 'linux' else 'ControlType.Tab',
                                     value='', selected=False, focused=False, description='', text='', bounds=None))
                if mutation == 'selected-row':
                    item['selected'] = True
                with self.subTest(system=system, mutation=mutation), self.assertRaises(AssertionError):
                    list_check(rows)

    def test_tabs_require_selection_no_root_tab_and_cases_require_refusal(self):
        for roles in (('page tab list', 'page tab', 'label', 'grouping', 'push button', 'list', 'list item'),
                      ('ControlType.Tab', 'ControlType.TabItem', 'ControlType.Text', 'ControlType.Group',
                       'ControlType.Button', 'ControlType.List', 'ControlType.ListItem')):
            # Open page: no yard tab, Pages contains only open pages, Tours row follows selection.
            rows = [
                dict(id=0, parent=None, name='Title Bar', role=roles[3], selected=False),
                dict(id=1, parent=0, name='Pages', role=roles[0], selected=False),
                dict(id=2, parent=1, name='Data table', role=roles[1], selected=True),
                dict(id=3, parent=None, name='Tours', role=roles[4], selected=True),
                dict(id=4, parent=None, name='Tours', role=roles[5], selected=False),
                dict(id=5, parent=4, name='Data table', role=roles[6], selected=True),
            ]
            tabs_check(rows, ['Data table'], 'Data table')
            # A stale S43 root tab must fail.
            with_root = copy.deepcopy(rows)
            with_root.insert(2, dict(id=6, parent=1, name='yard', role=roles[1], selected=False))
            with self.assertRaises(AssertionError):
                tabs_check(with_root, ['Data table'], 'Data table')
            # Unselected tour row must fail while visible in Tours list.
            bad_row = copy.deepcopy(rows)
            bad_row[5]['selected'] = False
            with self.assertRaises(AssertionError):
                tabs_check(bad_row, ['Data table'], 'Data table')
            # Variable startup: Tours side bar closed, Tours icon unselected.
            var_rows = [
                dict(id=0, parent=None, name='Title Bar', role=roles[3], selected=False),
                dict(id=1, parent=0, name='Pages', role=roles[0], selected=False),
                dict(id=2, parent=1, name='Data table', role=roles[1], selected=True),
                dict(id=3, parent=None, name='Tours', role=roles[4], selected=False),
            ]
            tabs_check(var_rows, ['Data table'], 'Data table', sidebar_closed=True)
            # No page open: no Pages list, plain yard title and hint restored.
            empty_rows = [
                dict(id=0, parent=None, name='Title Bar', role=roles[3], selected=False),
                dict(id=1, parent=0, name='yard', role=roles[2], selected=False),
                dict(id=2, parent=None, name=CATALOG['labels']['en']['hint'], role=roles[2], selected=False),
            ]
            tabs_check(empty_rows, [], None)
            bad_empty = copy.deepcopy(empty_rows)
            bad_empty.append(dict(id=3, parent=0, name='Pages', role=roles[0], selected=False))
            with self.assertRaises(AssertionError):
                tabs_check(bad_empty, [], None)
            # Cases refusal card check.
            case_rows = ([dict(id=0, parent=None, name='Cases', role=roles[0])]
                         + [dict(id=i + 1, parent=0, name=c, role=roles[1], selected=False)
                            for i, c in enumerate(('wide', 'selection', 'copy', 'empty'))]
                         + [dict(id=5, parent=None, name='Unknown or refused tour case', role=roles[2])])
            case_check(case_rows, 'Data table', 's45-unknown')
            case_rows[-1]['name'] = ''
            with self.assertRaises(AssertionError):
                case_check(case_rows, 'Data table', 's45-unknown')


class TraceEvidence(unittest.TestCase):
    def test_own_window_pid_is_recorded_later_in_the_run_span(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'home/logs').mkdir(parents=True)
            rows = [dict(kind='group-start', id=0, name='tour-list-view', fields={}),
                    dict(kind='group-start', id=1, name='tour-run', fields=dict(tour='layout_tour', case='card')),
                    dict(kind='line', group=1, level='DEBUG', message='fields recorded', fields=dict(pid=123)),
                    dict(kind='line', group=1, level='INFO', message='started own window', fields={})]
            path = root / 'home/logs/lifecycle.jsonl'
            path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
            trace_check(root, 'own-window')
            rows[2]['group'] = 2
            path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
            with self.assertRaises(AssertionError):
                trace_check(root, 'own-window')

    def test_routes_stop_and_lazy_initialization(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'home/logs').mkdir(parents=True)
            path = root / 'home/logs/lifecycle.jsonl'
            def write(rows):
                path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
            view = [dict(kind='group-start', id=99, name='tour-list-view', fields={})]
            rows = view + [dict(kind='group-start', id=i, name='tour-open', fields=dict(tour=tour, via=via))
                           for i, (tour, via) in enumerate((('data_table_tour', 'list'), ('rich_text_tour', 'list'), ('data_table_tour', 'palette')))]
            write(rows)
            trace_check(root, 'open')
            for i in range(len(rows)):
                write(rows[:i] + rows[i + 1:])
                with self.assertRaises(AssertionError):
                    trace_check(root, 'open')
            write(view)
            trace_check(root, 'list')
            write(view + [dict(kind='group-start', id=1, name='data-table-tour-init', fields={})])
            with self.assertRaises(AssertionError):
                trace_check(root, 'list')
            var_rows = [dict(kind='group-start', id=0, name='tour-open', fields=dict(tour='data_table_tour', via='variable')),
                        dict(kind='group-start', id=1, name='tour-open', fields=dict(tour='rich_text_tour', via='variable'))]
            write(var_rows)
            trace_check(root, 'variables')
            write(var_rows + view)
            with self.assertRaises(AssertionError):
                trace_check(root, 'variables')
            rows = view + [dict(kind='group-start', id=0, name='tour-case', fields=dict(tour='data_table_tour', case='empty'))]
            rows += [dict(kind='group-start', id=i + 1, name='tour-stop', fields=dict(tour='data_table_tour', reason=r))
                     for i, r in enumerate(('case', 'close', 'quit'))]
            rows += [dict(kind='group-start', id=i + 4, name='data-table-tour-init', fields={}) for i in range(2)]
            write(rows)
            trace_check(root, 'cases-and-close')
            for i in range(len(rows)):
                write(rows[:i] + rows[i + 1:])
                with self.assertRaises(AssertionError):
                    trace_check(root, 'cases-and-close')

    def test_all_scenarios_have_native_observations(self):
        for name in ('list', 'open', 'variables', 'unknown', 'cases-and-close', 'own-window', 'language'):
            self.assertTrue(any(s['op'] == 'observe' for s in plan(name)))


if __name__ == '__main__':
    unittest.main()
