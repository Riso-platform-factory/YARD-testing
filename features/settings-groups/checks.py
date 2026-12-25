"""Judge native S44 trees, screenshots and completed application streams."""
import importlib.util
import json
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text, display_text


CATALOG = {
    'en': dict(groups=('Preferences', 'System'), pages=('General', 'Appearance', 'Accessibility', 'Shortcuts', 'Network', 'Extensions'),
               sidebar='Settings sections', search='Search settings', settings='Settings', advanced='Advanced',
               descriptions=('Language and automatic updates.', 'Theme, fonts, and interface spacing.',
                             'Contrast, motion, and text scale.',
                             'Choose Change, then press one or two keys. Press Enter to save or Escape to cancel.',
                             'Configure the network proxy.', 'Manage application extensions.'),
               subgroups=('Theme', 'Font and spacing', 'Advanced'), empty='No settings match'),
    'vi': dict(groups=('Tùy chọn', 'Hệ thống'), pages=('Chung', 'Giao diện', 'Trợ năng', 'Phím tắt', 'Mạng', 'Tiện ích mở rộng'),
               sidebar='Các mục cài đặt', search='Tìm cài đặt', settings='Cài đặt', advanced='Nâng cao',
               descriptions=('Ngôn ngữ và cập nhật tự động.', 'Chủ đề, phông chữ và khoảng cách giao diện.',
                             'Độ tương phản, chuyển động và tỷ lệ chữ.',
                             'Chọn Thay đổi, rồi nhấn một hoặc hai tổ hợp phím. Nhấn Enter để lưu hoặc Escape để hủy.',
                             'Cấu hình máy chủ proxy mạng.', 'Quản lý các tiện ích mở rộng của ứng dụng.'),
               subgroups=('Chủ đề', 'Phông chữ và khoảng cách', 'Nâng cao'), empty='Không có cài đặt phù hợp'),
}
KEYS = ('general', 'appearance', 'accessibility', 'shortcuts', 'network', 'extensions')
OPTIONS = ('list item', 'ControlType.ListItem')
GROUPS = ('panel', 'section', 'grouping', 'ControlType.Group')


def below(rows, node, ancestor):
    parent = node.get('parent')
    while parent is not None:
        if parent == ancestor['id']:
            return True
        parent = rows[parent].get('parent')
    return False


def one(rows, name, roles=None):
    found = [r for r in rows if r['name'] == name and (roles is None or r['role'] in roles)]
    assert len(found) == 1, 'Missing or ambiguous native node: ' + name
    return found[0]


def check(rows, phase, locale='en', page='general'):
    c = CATALOG[locale]
    sidebar = one(rows, c['sidebar'], ('list box', 'list', 'ControlType.List'))
    search = one(rows, c['search'], ('entry', 'text', 'ControlType.Edit'))
    assert below(rows, search, sidebar), 'Search is outside sidebar'
    options = [r for r in rows if r['role'] in OPTIONS and below(rows, r, sidebar)]
    assert [r['name'] for r in options] == list(c['pages']), 'Page order or names wrong'
    assert [r['name'] for r in options if r['selected']] == [c['pages'][KEYS.index(page)]], 'Wrong selected page'
    for name, indexes in zip(c['groups'], ((0, 1, 2, 3), (4, 5))):
        group = one(rows, name, GROUPS)
        assert below(rows, group, sidebar), 'Group outside sidebar'
        assert [r['name'] for r in options if below(rows, r, group)] == [c['pages'][i] for i in indexes], 'Wrong group membership'
    assert options[0]['id'] < options[4]['id'], 'Wrong group order'
    names = [display_text(r) for r in rows]
    if phase == 'search':
        assert search['value'] == 'system', 'Search did not receive query'
        assert 'Appearance › Theme' in names and 'Accessibility › Accessibility' in names, 'Missing cross-page search groups'
        assert not any(n.startswith('Settings › ') for n in names), 'Selected page remains in search'
    elif phase == 'empty':
        assert search['value'] == 's44-nomatch-7291', 'Missing nonsense query'
        assert c['empty'] in names, 'Missing empty result'
        assert not any(' › ' in n for n in names), 'Page/results remain in empty search'
    else:
        title = c['pages'][KEYS.index(page)]
        assert c['settings'] + ' › ' + title in names, 'Missing breadcrumb'
        page_headings = [r for r in rows if r['name'] == title
                         and r['role'] in ('heading', 'ControlType.Text', 'ControlType.Header')
                         and not (r.get('parent') is not None
                                  and rows[r['parent']]['role'] in GROUPS
                                  and rows[r['parent']]['name'] == title)]
        assert len(page_headings) == 1, 'Missing or ambiguous native node: ' + title
        assert c['descriptions'][KEYS.index(page)] in names, 'Missing page description'
        if page == 'appearance':
            for name in c['subgroups'][:2]:
                one(rows, name, GROUPS)
        if phase in ('collapsed', 'expanded'):
            button = one(rows, c['advanced'], ('push button', 'ControlType.Button'))
            if button['role'] == 'ControlType.Button':
                assert button.get('expanded') is (phase == 'expanded'), 'Advanced expanded state wrong or unavailable'
            exposed = any('color customizations' in display_text(r).lower() for r in rows)
            assert exposed == (phase == 'expanded'), 'Advanced fields disagree with expanded state'
        if phase == 'keyboard':
            assert one(options, title, OPTIONS)['focused'], 'Arrows did not move sidebar focus'
        if phase == 'tab':
            focused = [r for r in rows if r['focused']]
            assert len(focused) == 1 and not below(rows, focused[0], sidebar), 'Tab did not enter page'
            body = one(rows, c['settings'], ('panel', 'pane', 'ControlType.Pane'))
            assert below(rows, focused[0], body), 'Tab escaped Settings body'
            assert focused[0]['role'] in ('entry', 'text', 'combo box', 'push button', 'check box',
                                         'ControlType.Edit', 'ControlType.ComboBox', 'ControlType.Button', 'ControlType.CheckBox'), 'Tab missed page control'


def _is_settings_identifier(text):
    return isinstance(text, str) and text.startswith(('settings-', 'settings_editor'))


def _has_search_text(value):
    if isinstance(value, str):
        return bool(re.search(r'\bsystem\b', value, re.IGNORECASE))
    if isinstance(value, dict):
        return any(_has_search_text(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_search_text(v) for v in value)
    return False


def trace_check(directory):
    directory = Path(directory)
    paths = list((directory / 'home/logs').glob('*.jsonl'))
    assert paths, 'Missing lifecycle trace'
    per_file = [
        (p, [json.loads(line) for line in p.read_text(encoding="utf-8-sig").splitlines() if line.strip()])
        for p in paths
    ]
    records = [r for _, file_records in per_file for r in file_records]
    selections = [r for r in records if r.get('kind') == 'group-start' and r.get('name') == 'settings-page-select']
    # GroupStart has no level field in this pin; the source uses info_span!.
    assert selections and all(set(r.get('fields', {})) == {'page'} for r in selections), 'Missing page-only selections'
    assert all(r.get('level', 'INFO') == 'INFO' for r in selections), 'Wrong selection level'
    assert {'appearance', 'network'}.issubset({r['fields']['page'] for r in selections}), 'Missing exercised page routes'
    forbidden = re.compile(r'(^|_)(value|query|search|text|input|draft)($|_)')
    non_settings_lines = {
        ('yard_shell::system_events', 'read system field'),
        ('yard_shell::system_events', 'reading changed'),
        ('yard_ui::a11y_preferences', 'effective preferences'),
    }
    for r in records:
        if r.get('kind') == 'line':
            if (r.get('target'), r.get('message')) in non_settings_lines:
                continue
            assert not any(forbidden.search(k.lower()) for k in r.get('fields', {})), 'Value/search field logged'
    for p, file_records in per_file:
        group_names = {
            r['id']: r.get('name') or ''
            for r in file_records
            if r.get('kind') == 'group-start' and 'id' in r
        }
        for r in file_records:
            kind = r.get('kind')
            if kind == 'group-start':
                is_settings = _is_settings_identifier(r.get('name')) or _is_settings_identifier(r.get('target'))
            else:
                is_settings = (
                    _is_settings_identifier(r.get('target'))
                    or _is_settings_identifier(group_names.get(r.get('group')))
                )
            if not is_settings:
                continue
            assert not _has_search_text(r.get('message')), 'Search text leaked in ' + p.name
            assert not _has_search_text(r.get('fields', {})), 'Search text leaked in ' + p.name
    for p in [*(directory / 'home/logs').glob('*'), directory / 'stdout.log', directory / 'stderr.log']:
        if p.is_file():
            data = p.read_text(encoding="utf-8-sig", errors='replace')
            assert not any(marker in data for marker in ('s44-nomatch-7291', 'S44-private-value-7291')), 'Private input leaked in ' + p.name


def dim_check(before, after):
    spec = importlib.util.spec_from_file_location('png_checks', Path(__file__).parents[1] / 'keyboard-navigation/checks.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    def brightest(path):
        w, h, channels, pixels = mod.read_png(path)
        values = sorted(sum(mod.pixel_rgb(pixels, channels, x, y)) / 3 for y in range(h) for x in range(w))
        return sum(values[-20:]) / 20
    assert brightest(before) - brightest(after) > 5, 'Nonmatching Network label did not dim'


if __name__ == '__main__':
    op, *args = sys.argv[1:]
    if op == 'tree': check(json.loads(Path(args[0]).read_text(encoding='utf-8-sig')), *args[1:])
    elif op == 'trace': trace_check(*args)
    elif op == 'dim': dim_check(*args)
    else: raise SystemExit('Unknown check: ' + op)
