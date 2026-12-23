"""Judge native page-tab trees and completed-process traces."""

import sys as _atspi_sys
from pathlib import Path as _AtspiPath
_atspi_sys.path.insert(0, str(_AtspiPath(__file__).resolve().parents[2] / 'scripts'))
from atspi_walk import skip_stale_node
import json
import re
from pathlib import Path
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text, display_text


NAMES = {
    'en': ('Pages', 'Settings', 'Close Settings', 'Search settings', 'Title Bar',
           'Choose a tour in the Tours side bar'),
    'vi': ('Các trang', 'Cài đặt', 'Đóng Cài đặt', 'Tìm cài đặt', 'Thanh tiêu đề',
           'Chọn một chuyến tham quan trong thanh bên Chuyến tham quan'),
}
TABLIST = ('page tab list', 'ControlType.Tab')
TAB = ('page tab', 'ControlType.TabItem')
BUTTON = ('push button', 'ControlType.Button')
GROUP = ('panel', 'grouping', 'section', 'ControlType.Group')
LABEL = ('label', 'static', 'ControlType.Text')


def below(rows, node, ancestor):
    parent = node.get('parent')
    while parent is not None:
        if parent == ancestor['id']:
            return True
        parent = rows[parent].get('parent')
    return False


def check(rows, phase, locale='en', title='Accessibility'):
    pages, settings, close, search, title_bar_name, hint = NAMES[locale]
    lists = [r for r in rows if r['role'] in TABLIST and r['name'] == pages]
    title_bars = [r for r in rows if r['role'] in GROUP and r['name'] == title_bar_name]
    if phase == 'tour-closed':
        assert not lists, 'Pages tab list must be absent when no page is open'
        assert not any(r['role'] in TAB and r['name'] in ('yard', title, settings)
                       for r in rows), 'Unexpected page tab when no page is open'
        assert len(title_bars) == 1, 'Expected one named Title Bar group'
        assert any(r['role'] in LABEL and display_text(r) == 'yard' and below(rows, r, title_bars[0])
                   for r in rows), 'Window title text missing from Title Bar with no page open'
        assert not any(r['name'] == search for r in rows), 'Hidden Settings body remains exposed'
        assert any(display_text(r) == hint for r in rows), 'Root hint label missing with no page open'
        return
    assert len(lists) == 1, 'Expected one named Pages tab list'
    tabs = [r for r in rows if r['role'] in TAB and below(rows, r, lists[0])]
    opened = phase in ('settings', 'escaped', 'root-open')
    expected = [title] + ([settings] if opened else [])
    assert [r['name'] for r in tabs] == expected, 'Wrong tab count/order/names'
    selected = settings if phase in ('settings', 'escaped') else title
    assert [r['name'] for r in tabs if r['selected']] == [selected], 'Wrong native tab selection'
    if title_bars:
        assert not any(r['role'] in LABEL and display_text(r) == 'yard' and below(rows, r, title_bars[0])
                       for r in rows), 'Window title text must be hidden while a page is open'
    if selected == settings:
        assert any(r['name'] == close and r['role'] in BUTTON and below(rows, r, tabs[1])
                   for r in rows), 'Missing named Settings tab close button'
        assert any(r['name'] == settings and r['role'] in ('panel', 'pane', 'ControlType.Pane')
                   for r in rows), 'Selected Settings body absent'
        assert any(r['name'] == search and r['focused'] for r in rows), 'Settings focus absent'
        breadcrumb = 'Settings › General' if locale == 'en' else 'Cài đặt › Chung'
        assert any(display_text(r) == breadcrumb for r in rows), 'Initial Settings page is not General'
        bodies = [r for r in rows if r['name'] == settings and
                  r['role'] in ('panel', 'pane', 'ControlType.Pane')]
        assert not any(r['name'] in ('Close', 'Đóng') and r['role'] in BUTTON
                       and any(below(rows, r, body) for body in bodies)
                       for r in rows), 'Settings has a standalone close button'
    else:
        close_title = f'Close {title}' if locale == 'en' else f'Đóng {title}'
        assert any(r['name'] == close_title and r['role'] in BUTTON and below(rows, r, tabs[0])
                   for r in rows), 'Missing named page tab close button'
        assert not any(r['name'] == search for r in rows), 'Hidden Settings body remains exposed'
        if phase in ('returned', 'root-open'):
            assert any(r['name'] == 'Name' and r['focused'] for r in rows), 'Page Name focus not restored'


def trace_check(directory):
    directory = Path(directory)
    logs = directory / 'home/logs'
    paths = list(logs.glob('*.jsonl'))
    assert paths, 'Missing lifecycle trace'
    rows = [json.loads(line) for p in paths for line in p.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    groups = {r['id']: r for r in rows if r.get('kind') == 'group-start'}
    selections = [r for r in groups.values() if r.get('name') == 'page-select']
    for via in ('key', 'open', 'close'):
        assert any(r.get('fields', {}).get('via') == via and r['fields'].get('page')
                   for r in selections), 'Missing page-select via=' + via
    assert any(r.get('kind') == 'line' and r.get('level') == 'DEBUG'
               and r.get('message') == 'root shown'
               and groups.get(r.get('group'), {}).get('name') == 'page-close'
               for r in rows), 'Missing DEBUG root shown line on closing last page'
    assert any(r.get('kind') == 'line' and r.get('level') == 'INFO'
               and r.get('message') == 'refused'
               and r.get('fields', {}).get('reason') == 'the root cannot be closed'
               and groups.get(r.get('group'), {}).get('name') == 'page-close'
               for r in rows), 'Missing INFO root-close refusal'
    # Shared report diagnostics classify startup/environment and after-close errors.
    # The S43 contract specifically forbids ERROR in page selections and closes.
    def page_action(group_id):
        while group_id in groups:
            group = groups[group_id]
            if group.get('name') in ('page-select', 'page-close'):
                return True
            group_id = group.get('parent')
        return False
    assert not any(r.get('level') == 'ERROR' and page_action(r.get('group'))
                   for r in rows), 'Unexpected page-action ERROR'
    # "yard" is also the product/module name; judge structured page values, not that substring.
    for r in rows:
        assert not any('title' in k.lower() for k in r.get('fields', {})), 'Title field leaked'
        if r.get('kind') == 'line':
            message = r.get('message', '')
            product_banner = (r.get('target') == 'yard_log::diagnostic_log' and
                              re.fullmatch(r'yard \S+ \(vn\.risotech\.yard\) starting', message))
            assert product_banner or not re.search(r'\byard\b', message), 'Root title logged in lifecycle message'
            values = dict(r.get('fields', {}))
            if not page_action(r.get('group')):
                if (r.get('target') == 'yard_app::startup' and message == 'app identity set'
                        and values.get('identifier') == 'vn.risotech.yard'):
                    values.pop('name', None)
                if r.get('target') == 'yard_shell::shell' and message == 'action handled':
                    values.pop('extension', None)
                if r.get('target') == 'yard_layout::tree' and message in ('root placed', 'node placed'):
                    values.pop('extension', None)
            assert 'yard' not in values.values(), 'Root title logged as field'
    for p in [*logs.glob('*'), directory / 'stdout.log', directory / 'stderr.log']:
        if p.is_file():
            data = p.read_text(encoding="utf-8-sig", errors='replace')
            data = data.replace('org.freedesktop.portal.Settings proxy caching', '<portal task>')
            data = re.sub(r'\btour_list::OpenSettings(?:Editor)?Tour\b', '<tour-action>', data)
            assert not any(title in data for title in ('Settings', 'Cài đặt')), 'Page title leaked in ' + p.name
            # Global diagnostics remain required by feature.json check_trace_errors.


def observe(pid, output, phase, locale):
    import gi
    gi.require_version('Atspi', '2.0')
    from gi.repository import Atspi, GLib
    Atspi.init()
    @skip_stale_node
    def walk(node, parent, rows):
        state = node.get_state_set()
        content = read_atspi_text(node, Atspi)
        row = dict(id=len(rows), parent=parent, name=node.get_name() or '',
                   role=node.get_role_name(), selected=state.contains(Atspi.StateType.SELECTED),
                   focused=state.contains(Atspi.StateType.FOCUSED),
                   text=content, value=content if node.get_role_name() in ('entry','text') else '')
        rows.append(row)
        for i in range(node.get_child_count()):
            child = node.get_child_at_index(i)
            if child is not None:
                walk(child, row['id'], rows)
    deadline = time.monotonic() + 10
    error = 'Application absent from AT-SPI'
    while time.monotonic() < deadline:
        rows = []
        try:
            desktop = Atspi.get_desktop(0)
            if desktop is not None:
                for i in range(desktop.get_child_count()):
                    app = desktop.get_child_at_index(i)
                    if app is not None and app.get_process_id() == int(pid):
                        walk(app, None, rows)
            Path(output).write_text(json.dumps(rows, ensure_ascii=False, indent=2))
            check(rows, phase, locale)
            return
        except (AssertionError, GLib.Error) as caught:
            error = str(caught)
        time.sleep(.2)
    raise SystemExit('Timed out observing page tabs: ' + error)


if __name__ == '__main__':
    operation, *args = sys.argv[1:]
    if operation == 'observe':
        observe(*args)
    elif operation == 'tree':
        check(json.loads(Path(args[0]).read_text(encoding='utf-8-sig')), *args[1:])
    elif operation == 'trace':
        trace_check(*args)
    else:
        raise SystemExit('Unknown page-tabs check: ' + operation)

