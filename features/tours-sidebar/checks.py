"""Native accessibility tree and lifecycle trace checks for S47 tours-sidebar."""

import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import display_text

GROUPS = ('panel', 'grouping', 'ControlType.Group')
TOOLBARS = ('tool bar', 'ControlType.ToolBar')
BUTTONS = ('push button', 'ControlType.Button')
TOGGLE_BUTTONS = ('toggle button', 'ControlType.Button')
ANY_BUTTONS = ('push button', 'toggle button', 'ControlType.Button')
LISTS = ('list', 'list box', 'ControlType.List')
ITEMS = ('list item', 'ControlType.ListItem')
TEXTS = ('label', 'static', 'ControlType.Text')
ENTRIES = ('entry', 'text', 'ControlType.Edit')
TABLISTS = ('page tab list', 'ControlType.Tab')
TABS = ('page tab', 'ControlType.TabItem')

TOUR_TITLE = 'Cache folder'
PAGE_CONTROL = 'Write sample'

STRINGS = {
    'en': {
        'title_bar': 'Title Bar',
        'activity_bar': 'Activity Bar',
        'toggle_left': 'Toggle Left Side Bar',
        'pages': 'Pages',
        'tours': 'Tours',
        'search': 'Search tours',
        'hint': 'Choose a tour in the Tours side bar',
        'close_tour': 'Close Cache folder',
        'stale_tours': 'Các chuyến tham quan',
        'stale_hint': 'Chọn một chuyến tham quan trong thanh bên Chuyến tham quan',
    },
    'vi': {
        'title_bar': 'Thanh tiêu đề',
        'activity_bar': 'Thanh hoạt động',
        'toggle_left': 'Bật/tắt thanh bên trái',
        'pages': 'Các trang',
        'tours': 'Các chuyến tham quan',
        'search': 'Tìm chuyến tham quan',
        'hint': 'Chọn một chuyến tham quan trong thanh bên Chuyến tham quan',
        'close_tour': 'Đóng Cache folder',
        'stale_tours': 'Tours',
        'stale_hint': 'Choose a tour in the Tours side bar',
    },
}


def by_id(rows):
    return {row['id']: row for row in rows}


def below(rows, node, ancestor):
    index = by_id(rows)
    parent = node.get('parent')
    while parent is not None:
        if parent == ancestor['id']:
            return True
        parent = index[parent].get('parent')
    return False


def one(rows, name, roles, ancestor=None):
    matches = [
        r for r in rows
        if r['name'] == name
        and r['role'] in roles
        and (ancestor is None or below(rows, r, ancestor))
    ]
    assert len(matches) == 1, f'Expected one {roles} named {name!r}, saw {len(matches)}'
    return matches[0]


def title_text_nodes(rows, title_bar):
    return [
        r for r in rows
        if r['role'] in TEXTS
        and display_text(r) == 'yard'
        and below(rows, r, title_bar)
    ]


def hint_nodes(rows, text):
    return [
        r for r in rows
        if r['role'] in TEXTS and display_text(r) == text
    ]


def valid_bounds(node):
    b = node.get('bounds')
    return b if isinstance(b, list) and len(b) == 4 and b[2] > 0 and b[3] > 0 else None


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


def check_root_chrome(rows, s, sidebar):
    title_bar = one(rows, s['title_bar'], GROUPS)
    one(rows, s['toggle_left'], ANY_BUTTONS, title_bar)
    assert title_text_nodes(rows, title_bar), 'Title bar must show "yard" as plain text when no page is open'
    assert not any(r['name'] == s['pages'] and r['role'] in TABLISTS for r in rows), (
        'No Pages tab list may exist when no page is open'
    )
    assert not any(r['role'] in TABS for r in rows), 'No page tab may exist when no page is open'

    hints = hint_nodes(rows, s['hint'])
    assert len(hints) == 1, f'Expected root hint {s["hint"]!r} in body, saw {len(hints)}'
    hint = hints[0]
    assert not below(rows, hint, sidebar), 'Root hint must live in the body, not inside the Tours side bar'
    sb, hb = valid_bounds(sidebar), valid_bounds(hint)
    if sb and hb:
        assert hb[0] >= sb[0] + sb[2] - 2, f'Root hint {hb} must lie in body right of side bar {sb}'


def check_open_chrome(rows, s):
    title_bar = one(rows, s['title_bar'], GROUPS)
    one(rows, s['toggle_left'], ANY_BUTTONS, title_bar)
    pages = one(rows, s['pages'], TABLISTS, title_bar)
    tabs = [r for r in rows if r['role'] in TABS and below(rows, r, pages)]
    assert [t['name'] for t in tabs] == [TOUR_TITLE], (
        f'Expected single page tab [{TOUR_TITLE!r}], saw {[t["name"] for t in tabs]}'
    )
    tab = tabs[0]
    assert tab.get('selected') is True, f'{TOUR_TITLE!r} page tab must be selected'
    one(rows, s['close_tour'], BUTTONS, tab)
    assert not title_text_nodes(rows, title_bar), 'Plain "yard" title text must disappear when a page tab is open'
    assert not hint_nodes(rows, s['hint']), 'Root hint must disappear when a page is open'
    return one(rows, PAGE_CONTROL, BUTTONS)


def check_sidebar_open(rows, s):
    activity_bar = one(rows, s['activity_bar'], TOOLBARS)
    icon = one(rows, s['tours'], TOGGLE_BUTTONS, activity_bar)
    assert view_icon_toggled(icon) is True, (
        f'Activity Bar icon {s["tours"]!r} must be toggled on while side bar is open'
    )
    sidebar = one(rows, s['tours'], GROUPS)
    tours_list = one(rows, s['tours'], LISTS, sidebar)
    one(rows, s['search'], ENTRIES, sidebar)
    items = [r for r in rows if r['role'] in ITEMS and below(rows, r, tours_list)]
    assert items, 'Tours side bar list must contain tour rows'
    return sidebar, tours_list, items


def check_tree(rows, phase, locale='en'):
    assert locale in STRINGS, f'Unsupported locale {locale!r}'
    s = STRINGS[locale]

    if phase in ('fresh', 'closed', 'vi', 'restored-en'):
        sidebar, _, items = check_sidebar_open(rows, s)
        check_root_chrome(rows, s, sidebar)
        selected_rows = [r['name'] for r in items if r.get('selected')]
        assert not selected_rows, f'No tour row may be selected when root is shown: {selected_rows}'
        assert not any(
            r['name'] == s['stale_tours'] and r['role'] in ANY_BUTTONS + GROUPS + LISTS
            for r in rows
        ), f'Stale {s["stale_tours"]!r} label still present under locale {locale!r}'
        assert not hint_nodes(rows, s['stale_hint']), f'Stale hint still present under locale {locale!r}'
        return

    if phase == 'opened':
        _, tours_list, items = check_sidebar_open(rows, s)
        check_open_chrome(rows, s)
        row = one(rows, TOUR_TITLE, ITEMS, tours_list)
        assert row.get('selected') is True, f'{TOUR_TITLE!r} row must be selected when its page is active'
        selected_rows = [r['name'] for r in items if r.get('selected')]
        assert selected_rows == [TOUR_TITLE], f'Expected only {TOUR_TITLE!r} selected, saw {selected_rows}'
        return

    if phase == 'row-focused':
        sidebar, tours_list, items = check_sidebar_open(rows, s)
        check_root_chrome(rows, s, sidebar)
        row = one(rows, TOUR_TITLE, ITEMS, tours_list)
        assert row.get('focused') is True, f'{TOUR_TITLE!r} row must have keyboard focus before Enter'
        assert not row.get('selected'), f'{TOUR_TITLE!r} row must not be selected before opening'
        assert not [r['name'] for r in items if r.get('selected')], 'No tour row may be selected before opening'
        return

    if phase == 'entered':
        sidebar, tours_list, items = check_sidebar_open(rows, s)
        write_btn = check_open_chrome(rows, s)
        row = one(rows, TOUR_TITLE, ITEMS, tours_list)
        assert row.get('selected') is True, f'{TOUR_TITLE!r} row must be selected after Enter'
        assert not row.get('focused'), f'{TOUR_TITLE!r} row must release keyboard focus after Enter'
        assert [r['name'] for r in items if r.get('selected')] == [TOUR_TITLE], 'Only opened tour row may be selected'
        assert not any(r.get('focused') and below(rows, r, sidebar) for r in rows), (
            'Enter must move keyboard focus out of the Tours side bar into the opened page'
        )
        assert write_btn.get('focused') is True, (
            f'Enter must move keyboard focus into the opened page ({PAGE_CONTROL!r} button)'
        )
        return

    if phase == 'variable':
        activity_bar = one(rows, s['activity_bar'], TOOLBARS)
        icon = one(rows, s['tours'], TOGGLE_BUTTONS, activity_bar)
        assert view_icon_toggled(icon) is False, (
            f'Activity Bar icon {s["tours"]!r} must be toggled off while side bar is closed'
        )
        assert not any(r['name'] == s['tours'] and r['role'] in GROUPS for r in rows), (
            'Tours side bar group must start closed under a page tour variable'
        )
        assert not any(r['name'] == s['tours'] and r['role'] in LISTS for r in rows), (
            'Tours list must not be shown when side bar starts closed'
        )
        assert not any(r['name'] == s['search'] and r['role'] in ENTRIES for r in rows), (
            'Search tours input must not be shown when side bar starts closed'
        )
        check_open_chrome(rows, s)
        return

    raise AssertionError(f'Unknown tours-sidebar phase {phase!r}')


def load_trace(directory):
    _scripts = str(Path(__file__).resolve().parents[2] / 'scripts')
    if _scripts not in sys.path:
        sys.path.insert(0, _scripts)
    from logs import iter_lifecycle_lines
    rows = []
    for raw in iter_lifecycle_lines(Path(directory) / 'home/logs'):
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def trace_check(directory, case_slug, os_name=None):
    directory = Path(directory)
    home = directory / 'home'
    resolved_os = os_name or ('windows' if os.name == 'nt' else 'linux')
    os.environ.setdefault('RESULTS', str(directory.resolve().parent))
    from results import diagnostic_check

    detail, failed, _, restarts, _ = diagnostic_check(
        directory.name,
        resolved_os,
        None,
        (),
        check_trace_errors=True,
        home=home,
        check_warnings=True,
    )
    assert not failed and not restarts, detail

    rows = load_trace(directory)
    groups = [r for r in rows if r.get('kind') == 'group-start']
    lines = [r for r in rows if r.get('kind') == 'line']
    group_by_id = {g['id']: g for g in groups}

    def has_group(name, **fields):
        return any(
            g.get('name') == name
            and all(g.get('fields', {}).get(k) == v for k, v in fields.items())
            for g in groups
        )

    if case_slug == 'fresh':
        assert has_group('tour-list-view'), 'Expected DEBUG tour-list-view group when fresh window opens Tours side bar'
        assert not has_group('tour-open'), 'Fresh window must not open any tour'
        assert not has_group('cache-tour-init'), 'Fresh window must not initialize cache_tour'
    elif case_slug == 'open':
        assert has_group('tour-list-view'), 'Expected tour-list-view group'
        assert has_group('tour-open', tour='cache_tour', via='list'), 'Expected tour-open{tour=cache_tour, via=list}'
        assert has_group('page-open', page='tour:cache_tour'), 'Expected page-open for tour:cache_tour'
        assert has_group('page-close', page='tour:cache_tour'), 'Expected page-close for tour:cache_tour'
        root_shown = [
            l for l in lines
            if l.get('level') == 'DEBUG'
            and l.get('message') == 'root shown'
            and group_by_id.get(l.get('group'), {}).get('name') == 'page-close'
        ]
        assert root_shown, 'Expected DEBUG "root shown" inside page-close when closing last page'
    elif case_slug == 'enter':
        assert has_group('tour-list-view'), 'Expected tour-list-view group'
        assert has_group('tour-open', tour='cache_tour', via='list'), 'Expected tour-open{tour=cache_tour, via=list}'
        assert has_group('page-open', page='tour:cache_tour'), 'Expected page-open for tour:cache_tour'
    elif case_slug == 'variable':
        assert has_group('tour-open', tour='cache_tour', via='variable'), (
            'Expected tour-open{tour=cache_tour, via=variable}'
        )
        assert has_group('cache-tour-init'), 'Expected cache-tour-init for CACHE_TOUR=1'
        assert has_group('page-select', page='tour:cache_tour'), (
            'Expected page-select for tour:cache_tour when started via variable'
        )
        assert not has_group('tour-list-view'), (
            'Page tour variable starts side bar closed and must not mount tour-list-view'
        )
    elif case_slug == 'vi':
        assert has_group('tour-list-view'), 'Expected tour-list-view group'
        assert not has_group('tour-open'), 'tours-sidebar-vi must not open a tour'
        applied = [
            l for l in lines
            if l.get('message') == 'applied'
            and group_by_id.get(l.get('group'), {}).get('name') == 'locale-apply'
            and group_by_id.get(l.get('group'), {}).get('fields', {}).get('status') == 'matched'
        ]
        assert len(applied) >= 2, f'Expected live vi and en locale-apply events, saw {len(applied)}'
    else:
        raise AssertionError(f'Unknown tours-sidebar case slug {case_slug!r}')


def main():
    cmd = sys.argv[1]
    if cmd == 'tree':
        path = Path(sys.argv[2])
        phase = sys.argv[3]
        locale = sys.argv[4] if len(sys.argv) > 4 else 'en'
        rows = json.loads(path.read_text(encoding='utf-8-sig'))
        check_tree(rows, phase, locale)
        print(f'Verified tours-sidebar tree phase={phase} locale={locale} ({len(rows)} nodes).')
    elif cmd == 'trace':
        os_name = sys.argv[4] if len(sys.argv) > 4 else None
        trace_check(sys.argv[2], sys.argv[3], os_name=os_name)
        print(f'Verified tours-sidebar trace for {sys.argv[3]}.')
    else:
        raise SystemExit(f'Unknown command {cmd!r}')


if __name__ == '__main__':
    main()
