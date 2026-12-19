"""Native S45/S47 evidence; catalog.json is a snapshot of the pinned dev catalog."""
import json
from pathlib import Path
import sys
import unicodedata
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text, display_text


CATALOG = json.loads(Path(__file__).with_name('catalog.json').read_text(encoding="utf-8-sig"))
TABLIST = ('page tab list', 'ControlType.Tab')
TAB = ('page tab', 'ControlType.TabItem')
LIST = ('list', 'list box', 'ControlType.List')
ITEM = ('list item', 'ControlType.ListItem')
GROUP = ('panel', 'grouping', 'section', 'ControlType.Group')
BUTTON = ('push button', 'ControlType.Button')
TOGGLE_BUTTON = ('toggle button', 'ControlType.Button')
LABEL = ('label', 'static', 'ControlType.Text')
TITLE_BAR = {'en': 'Title Bar', 'vi': 'Thanh tiêu đề'}
PAGES_NAME = {'en': 'Pages', 'vi': 'Các trang'}


def trace_groups(rows):
    groups={r['id']:dict(r,fields=dict(r.get('fields',{}))) for r in rows if r.get('kind')=='group-start'}
    for r in rows:
        if r.get('kind')=='line' and r.get('message')=='fields recorded' and r.get('group') in groups:
            groups[r['group']]['fields'].update(r.get('fields',{}))
    return list(groups.values())


def below(rows, row, ancestor):
    parent = row.get('parent')
    while parent is not None:
        if parent == ancestor['id']: return True
        parent = rows[parent].get('parent')
    return False


def one(rows, name, roles=None):
    found = [r for r in rows if r['name'] == name and (roles is None or r['role'] in roles)]
    assert len(found) == 1, 'Missing or ambiguous native node: ' + name
    return found[0]


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text.casefold()) if not unicodedata.combining(c))


def has_bounds(row):
    b = row.get('bounds')
    return isinstance(b, (list, tuple)) and len(b) == 4 and b[2] > 0 and b[3] > 0


def view_icon_toggled(icon):
    """Return True/False from native toggle-button state, or None when absent."""
    role = icon.get('role')
    if role == 'ControlType.Button':
        state = icon.get('toggle_state')
        if state == 'On':
            return True
        if state == 'Off':
            return False
        return None
    if role == 'toggle button':
        pressed = icon.get('pressed')
        checked = icon.get('checked')
        if not isinstance(pressed, bool) and not isinstance(checked, bool):
            return None
        return bool(pressed) or bool(checked)
    return None


def list_check(rows, locale='en', query=''):
    labels = CATALOG['labels'][locale]
    icon = one(rows, labels['title'], TOGGLE_BUTTON)
    assert view_icon_toggled(icon) is True, 'Tours Activity Bar icon must be toggled on while side bar is open'
    sidebar = one(rows, labels['title'], GROUP)
    root = one(rows, labels['title'], LIST)
    assert below(rows, root, sidebar), 'Tours list must live inside the Tours left side bar'
    search = one(rows, labels['search'], ('entry','text','ControlType.Edit'))
    assert below(rows, search, sidebar), 'Search tours input must live inside the Tours left side bar'
    assert search.get('value', '') == query, 'Search query was not entered'
    expected = [t for t in CATALOG['tours'] if fold(query) in fold(t['title']) or fold(query) in fold(t['description'])]
    groups = [g for g in CATALOG['groups'] if any(t['group'] == g for t in expected)]
    native_groups = [r for r in rows if r['role'] in GROUP and below(rows,r,root)]
    assert [r['name'] for r in native_groups] == [labels['group.'+g] for g in groups], 'Group order/filter wrong'
    items = [r for r in rows if r['role'] in ITEM and below(rows,r,root)]
    ordered = [t for g in groups for t in sorted(expected,key=lambda t:t['title']) if t['group']==g]
    assert [r['name'] for r in items] == [t['title'] for t in ordered], 'Rows missing, unsorted or not filtered'
    assert not any(r['selected'] for r in items), 'No tour row may be selected with no page open'
    for row,t in zip(items,ordered):
        assert row.get('description') == t['description'], 'Screen reader description missing'
        group = next(r for r in native_groups if r['name']==labels['group.'+t['group']])
        assert below(rows,row,group), 'Wrong tour group'
        text = [display_text(r) for r in rows if below(rows,r,row)]
        assert row['name']==t['title'] and row['description']==t['description'], 'Visible row text missing'
        tag = labels['own_window'] if t['own'] else labels['uses_system'] if t['system'] else None
        if tag:
            assert tag in text, 'Missing tour tag text'
    if items and has_bounds(sidebar):
        sx, _, sw, _ = sidebar['bounds']
        bounded = [r for r in items if has_bounds(r)]
        assert bounded, 'Tour rows have no drawn bounds'
        for r in bounded:
            rx, _, rw, _ = r['bounds']
            assert rx >= sx - 4 and rx + rw <= sx + sw + 4, 'Tour row lies outside left side bar bounds'
            assert rw >= sw * 0.65, 'Tour row does not fill left side bar width'
    text = [display_text(r) for r in rows]
    assert (labels['empty'] in text) == (not expected), 'Wrong no-match state'
    assert labels['hint'] in text, 'Root hint missing with no page open'
    assert not any(r['role'] in TABLIST and r['name'] == PAGES_NAME[locale] for r in rows), 'Pages tab list present with no page open'
    title_bar = one(rows, TITLE_BAR[locale], GROUP)
    assert any(r['role'] in LABEL and display_text(r) == 'yard' and below(rows, r, title_bar) for r in rows), 'Window title text missing from Title Bar'


def tabs_check(rows, titles, selected, locale='en', sidebar_closed=False):
    labels = CATALOG['labels'][locale]
    title_bar = one(rows, TITLE_BAR[locale], GROUP)
    lists = [r for r in rows if r['role'] in TABLIST and r['name'] == PAGES_NAME[locale]]
    if not titles:
        assert not lists, 'Pages tab list must be absent with no page open'
        assert not any(r['role'] in TAB and r['name'] == 'yard' for r in rows), 'Root must not have a tab'
        assert any(r['role'] in LABEL and display_text(r) == 'yard' and below(rows, r, title_bar) for r in rows), 'Window title text missing after closing last page'
        text = [display_text(r) for r in rows]
        assert labels['hint'] in text, 'Root hint missing after closing last page'
        tour_lists = [r for r in rows if r['role'] in LIST and r['name'] == labels['title']]
        if tour_lists:
            assert not any(r['role'] in ITEM and below(rows, r, tour_lists[0]) and r['selected'] for r in rows), 'Tour row remained selected after closing last page'
        return
    assert len(lists) == 1, 'Missing or ambiguous native node: ' + PAGES_NAME[locale]
    pages = lists[0]
    tabs = [r for r in rows if r['role'] in TAB and below(rows, r, pages)]
    assert [r['name'] for r in tabs] == list(titles), 'Wrong open tour tabs'
    assert [r['name'] for r in tabs if r['selected']] == [selected], 'Wrong selected tour'
    assert not any(r['role'] in LABEL and display_text(r) == 'yard' and below(rows, r, title_bar) for r in rows), 'Window title text must be hidden while a page is open'
    if sidebar_closed:
        assert not any(r['role'] in LIST and r['name'] == labels['title'] for r in rows), 'Tours side bar must start closed when a page tour variable is set'
        assert not any(r['role'] in GROUP and r['name'] == labels['title'] for r in rows), 'Tours side bar group must be absent when closed'
        icon = one(rows, labels['title'], TOGGLE_BUTTON)
        assert view_icon_toggled(icon) is False, 'Tours Activity Bar icon must be toggled off while side bar is closed'
    else:
        tour_lists = [r for r in rows if r['role'] in LIST and r['name'] == labels['title']]
        if tour_lists:
            icon = one(rows, labels['title'], TOGGLE_BUTTON)
            assert view_icon_toggled(icon) is True, 'Tours Activity Bar icon must be toggled on while side bar is open'
            visible = [r for r in rows if r['role'] in ITEM and below(rows, r, tour_lists[0])]
            expected_selected = [selected] if any(r['name'] == selected for r in visible) else []
            assert [r['name'] for r in visible if r['selected']] == expected_selected, 'Selected tour row does not match active page'


def case_check(rows, title, case):
    cases = one(rows,'Cases',('page tab list','ControlType.Tab'))
    tour = next(t for t in CATALOG['tours'] if t['title']==title)
    tabs = [r for r in rows if r['role'] in TAB and below(rows,r,cases)]
    assert [r['name'] for r in tabs] == tour['cases'], 'Wrong case tabs/order'
    assert [r['name'] for r in tabs if r['selected']] == ([case] if case in tour['cases'] else []), 'Wrong selected case'
    text = [display_text(r) for r in rows]
    if case in tour['cases']:
        assert 'Unknown or refused tour case' not in text, 'Known case refused'
        assert any(r['name']==title and r['role'] in ('heading','ControlType.Text','ControlType.Header') for r in rows), 'Card title missing'
        if title=='Data table' and case=='empty':
            assert 'The header stays when the snapshot is empty.' in text, 'Case card was not rebuilt'
    else:
        assert text.count('Unknown or refused tour case') == 1, 'Expected exactly one refusal card'


def trace_check(directory, scenario):
    paths=list((Path(directory)/'home/logs').glob('*.jsonl'))
    assert paths, 'Missing trace'
    rows=[json.loads(line) for p in paths for line in p.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    groups=trace_groups(rows)
    def event(name, **fields):
        matches=[r for r in groups if r['name']==name and all(r.get('fields',{}).get(k)==v for k,v in fields.items())]
        assert matches, f'Missing {name} {fields}'
        expected_level = 'DEBUG' if name in ('tour-stop', 'tour-list-view') else 'INFO'
        assert all(r.get('level', expected_level)==expected_level for r in matches), 'Wrong span level'
        return matches
    if scenario in ('list','language'):
        event('tour-list-view')
        assert not any(r['name'].endswith('-tour-init') for r in groups), 'Unselected tour initialized'
    elif scenario=='open':
        event('tour-list-view')
        event('tour-open',tour='data_table_tour',via='list')
        event('tour-open',tour='rich_text_tour',via='list')
        event('tour-open',tour='data_table_tour',via='palette')
    elif scenario=='variables':
        event('tour-open',tour='data_table_tour',via='variable')
        event('tour-open',tour='rich_text_tour',via='variable')
        assert not any(r['name']=='tour-list-view' for r in groups), 'Closed Tours side bar must not build its view on startup'
    elif scenario=='unknown':
        assert any(r.get('kind')=='line' and r.get('level')=='WARN' and r.get('message')=='unknown data table tour case' for r in rows), 'Missing refusal WARN'
        assert not any(r['name']=='tour-list-view' for r in groups), 'Closed Tours side bar must not build its view on startup'
    elif scenario=='cases-and-close':
        event('tour-list-view')
        event('tour-case',tour='data_table_tour',case='empty')
        for reason in ('case','close','quit'): event('tour-stop',tour='data_table_tour',reason=reason)
        assert sum(r['name']=='data-table-tour-init' for r in groups)==2, 'Reopening rebuilt a kept card'
    elif scenario=='own-window':
        event('tour-list-view')
        run=event('tour-run',tour='layout_tour',case='card')
        assert all(int(r['fields'].get('pid',0))>0 for r in run), 'Missing child PID'
    for p in [*paths,Path(directory)/'stdout.log',Path(directory)/'stderr.log']:
        if p.exists(): assert 's45-nomatch-7291' not in p.read_text(encoding="utf-8-sig", errors='replace'), 'Search query leaked'


def check(rows, spec):
    frames=[r for r in rows if r['role'] in ('frame','window','ControlType.Window')]
    top_frames=[r for r in frames if not any(other is not r and below(rows,r,other) for other in frames)]
    assert top_frames and all(r['name']=='yard' for r in top_frames), 'Native product title changed'
    if spec['kind']=='list': list_check(rows,spec.get('locale','en'),spec.get('query',''))
    elif spec['kind']=='tabs':
        tabs_check(rows,spec['titles'],spec['selected'],spec.get('locale','en'),spec.get('sidebar_closed',False))
        if 'case' in spec: case_check(rows,spec['selected'],spec['case'])
    elif spec['kind']=='own':
        tabs_check(rows,['Layout'],'Layout')
        one(rows,'Run card in its own window',('push button','ControlType.Button'))
        text=[display_text(r) for r in rows]
        assert 'card' in text and any('root' in t.lower() for t in text), 'Own-window instructions missing'
    elif spec['kind']=='palette':
        dialog=one(rows,'Command palette',('dialog','ControlType.Window','ControlType.Pane'))
        option=one(rows,'Tours: Open Data table',ITEM)
        assert below(rows,option,dialog) and option['selected'], 'Tour palette command not selected'


if __name__=='__main__':
    op,*args=sys.argv[1:]
    if op=='tree':
        spec=Path(args[1][1:]).read_text(encoding='utf-8-sig') if args[1].startswith('@') else args[1]
        check(json.loads(Path(args[0]).read_text(encoding='utf-8-sig')),json.loads(spec))
    elif op=='trace': trace_check(*args)
