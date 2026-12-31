"""Native AT-SPI/UIA accessibility tree and lifecycle trace checks for #83 list-row-controls."""

import json
import os
from pathlib import Path
import re
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import iter_lifecycle_lines, lifecycle_paths

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))

LISTS = ('list', 'ControlType.List')
LIST_ITEMS = ('list item', 'ControlType.ListItem')
RADIO_GROUPS = ('panel', 'grouping', 'ControlType.Group')
RADIO_BUTTONS = ('radio button', 'ControlType.RadioButton')
BUTTONS = ('push button', 'ControlType.Button')
SWITCHES = ('toggle button', 'ControlType.Button')
STATUSES = ('status bar', 'ControlType.StatusBar')
TEXT_ROLES = ('label', 'static', 'ControlType.Text')

LIST_NAME = 'Messages with controls'
ROW0_NAME = 'Row 0'
ROW1_NAME = 'Row 1'
REMOVE_BUTTON_NAME = 'Remove active row in 2 s'
REBUILD_BUTTON_NAME = 'Rebuild active row in 2 s'

ROW0_EXPECTED_CONTROL_ORDER = [
    'Question',
    'Send',
    'Approve',
    'Hold',
    'Reject',
    'Open evidence',
    'Pin',
]
QUESTION_OPTIONS = ['Option 1', 'Option 2', 'Option 3']

FORBIDDEN_ID_PREFIX = 'virtual-list-tour-controls-row'
FORBIDDEN_LABELS = (
    LIST_NAME,
    'Message details',
    ROW0_NAME,
    ROW1_NAME,
    'Question',
    'Option 1',
    'Option 2',
    'Option 3',
    'Send',
    'Approve',
    'Hold',
    'Reject',
    'Open evidence',
    'Pin',
)

VALID_FOCUS_VIAS = ('tab', 'shift-tab', 'click')
VALID_LEAVE_REASONS = ('escape', 'arrow', 'shift-tab', 'removed', 'scrolled-away', 'gone')


def by_id(rows):
    return {row['id']: row for row in rows}


def below(rows, node, ancestor):
    index = by_id(rows)
    parent = node.get('parent')
    seen = set()
    while parent is not None and parent not in seen:
        if parent == ancestor['id']:
            return True
        seen.add(parent)
        parent_row = index.get(parent)
        parent = parent_row.get('parent') if parent_row else None
    return False


def valid_bounds(node):
    b = node.get('bounds')
    if isinstance(b, (list, tuple)) and len(b) == 4 and b[2] > 0 and b[3] > 0:
        return [int(b[0]), int(b[1]), int(b[2]), int(b[3])]
    return None


def is_windows_tree(rows):
    return any(str(r.get('role') or '').startswith('ControlType.') for r in rows)


def is_radio_group(row, windows):
    if windows:
        return row.get('role') == 'ControlType.Group' and row.get('aria_role') == 'radiogroup'
    return row.get('role') in ('panel', 'grouping')


def is_radio_button(row, windows):
    if windows:
        return (
            row.get('role') == 'ControlType.RadioButton'
            and row.get('aria_role') in ('', 'radio', None)
        )
    return row.get('role') == 'radio button'


def is_button(row, windows):
    if windows:
        return (
            row.get('role') == 'ControlType.Button'
            and row.get('aria_role') != 'switch'
            and row.get('toggle_state') is None
        )
    return row.get('role') == 'push button'


def is_switch(row, windows):
    if windows:
        return (
            row.get('role') == 'ControlType.Button'
            and row.get('aria_role') == 'switch'
            and row.get('toggle_state') in ('On', 'Off', 'Indeterminate')
        )
    return row.get('role') == 'toggle button'


def is_radio_selected(row, windows):
    if windows:
        return row.get('selected') is True
    return row.get('checked') is True or row.get('selected') is True


def is_switch_on(row, windows):
    if windows:
        return row.get('toggle_state') == 'On'
    return row.get('pressed') is True


def check_button_enabled(node, expected_enabled, windows):
    """Verify button enabled/disabled state.

    Returns True when Linux AT-SPI keeps Enabled|Sensitive on a disabled push button
    while AccessKit already removed Action::Click (known defect YARD#27).
    """
    name = node.get('name')
    if windows:
        if expected_enabled:
            assert node.get('enabled') is True, f'Expected UIA button {name!r} enabled: {node}'
            assert node.get('invocable') is True, (
                f'Expected enabled UIA button {name!r} to support InvokePattern: {node}'
            )
        else:
            assert node.get('enabled') is False, f'Expected UIA button {name!r} disabled: {node}'
            assert node.get('invocable') is False, (
                f'Expected disabled UIA button {name!r} to omit InvokePattern: {node}'
            )
        return False

    if expected_enabled:
        assert node.get('enabled') is True and node.get('sensitive') is True, (
            f'Expected AT-SPI button {name!r} Enabled|Sensitive: {node}'
        )
        assert isinstance(node.get('n_actions'), int) and node['n_actions'] >= 1, (
            f'Expected enabled AT-SPI button {name!r} to expose click action: {node}'
        )
        return False

    assert node.get('n_actions') == 0, (
        f'Expected disabled AT-SPI button {name!r} to expose zero actions (Action::Click removed): {node}'
    )
    if node.get('enabled') is True and node.get('sensitive') is True:
        return True
    return False


def status_text(row):
    return row.get('name') or row.get('text') or ''


def assert_status(rows, expected):
    statuses = [
        r for r in rows
        if r.get('role') in STATUSES and ' rows ' in status_text(r)
    ]
    assert len(statuses) == 1, (
        f'Expected one VirtualList status bar reading {expected!r}, '
        f'saw {[status_text(s) for s in statuses]}'
    )
    actual = status_text(statuses[0])
    assert actual == expected, f'Expected status line {expected!r}, saw {actual!r}'
    return statuses[0]


def find_list_and_rows(rows, *, expected_total=200):
    lists = [r for r in rows if r.get('role') in LISTS and r.get('name') == LIST_NAME]
    assert len(lists) == 1, (
        f'Expected one list ({LISTS}) named {LIST_NAME!r}, saw {len(lists)}'
    )
    list_node = lists[0]
    assert valid_bounds(list_node), f'List {LIST_NAME!r} has no valid bounds: {list_node}'

    items = [
        r for r in rows
        if r.get('parent') == list_node['id'] and r.get('role') in LIST_ITEMS
    ]
    assert len(items) >= 2, f'Expected at least 2 built list items, saw {len(items)}'
    assert len(items) < expected_total, (
        f'Virtual list should build only visible/overdraw rows (< {expected_total}), saw {len(items)}'
    )
    return list_node, items


def find_outside_button(rows, list_node, name, windows):
    matches = [
        r for r in rows
        if r.get('name') == name
        and is_button(r, windows)
        and r['id'] != list_node['id']
        and not below(rows, r, list_node)
    ]
    assert len(matches) == 1, f'Expected one button {name!r} outside list, saw {len(matches)}'
    assert valid_bounds(matches[0]), f'Button {name!r} has no valid bounds: {matches[0]}'
    return matches[0]


def inspect_row0_controls(rows, row0, *, send_enabled=False, option2_selected=False, windows=None):
    if windows is None:
        windows = is_windows_tree(rows)
    direct = [
        r for r in rows
        if r.get('parent') == row0['id'] and r.get('role') not in TEXT_ROLES
    ]
    names = [r.get('name') for r in direct]
    assert names == ROW0_EXPECTED_CONTROL_ORDER, (
        f'Expected Row 0 control children in order {ROW0_EXPECTED_CONTROL_ORDER}, saw {names}'
    )
    question, send, approve, hold, reject, evidence, pin = direct

    assert is_radio_group(question, windows), f'Expected Question RadioGroup role, saw {question}'
    assert is_button(send, windows), f'Expected Send Button role, saw {send}'
    assert is_button(approve, windows), f'Expected Approve Button role, saw {approve}'
    assert is_button(hold, windows), f'Expected Hold Button role, saw {hold}'
    assert is_button(reject, windows), f'Expected Reject Button role, saw {reject}'
    assert is_button(evidence, windows), f'Expected Open evidence Button role, saw {evidence}'
    assert is_switch(pin, windows), f'Expected Pin Switch role, saw {pin}'

    options = [
        r for r in rows
        if r.get('parent') == question['id'] and r.get('role') not in TEXT_ROLES
    ]
    opt_names = [r.get('name') for r in options]
    assert opt_names == QUESTION_OPTIONS, (
        f'Expected Question options {QUESTION_OPTIONS}, saw {opt_names}'
    )
    for idx, opt in enumerate(options):
        assert is_radio_button(opt, windows), f'Expected RadioButton for {opt_names[idx]!r}, saw {opt}'
        assert opt.get('enabled') is True, f'Expected radio {opt_names[idx]!r} enabled: {opt}'
        if not windows:
            assert opt.get('sensitive') is True, f'Expected radio {opt_names[idx]!r} sensitive: {opt}'
        assert opt.get('position') == idx + 1, (
            f'Expected radio {opt_names[idx]!r} position {idx + 1}, saw {opt.get("position")}'
        )
        assert opt.get('size') == 3, (
            f'Expected radio {opt_names[idx]!r} setsize 3, saw {opt.get("size")}'
        )
        expected_sel = option2_selected and idx == 1
        actual_sel = is_radio_selected(opt, windows)
        assert actual_sel is expected_sel, (
            f'Expected radio {opt_names[idx]!r} selected={expected_sel}, saw {actual_sel} ({opt})'
        )

    yard27_buttons = []
    if check_button_enabled(send, send_enabled, windows):
        yard27_buttons.append('Send')
    check_button_enabled(approve, True, windows)
    check_button_enabled(hold, True, windows)
    if check_button_enabled(reject, False, windows):
        yard27_buttons.append('Reject')
    check_button_enabled(evidence, True, windows)

    assert pin.get('enabled') is True, f'Expected Pin switch enabled: {pin}'
    if not windows:
        assert pin.get('sensitive') is True, f'Expected Pin switch sensitive: {pin}'
        assert isinstance(pin.get('n_actions'), int) and pin['n_actions'] >= 1, (
            f'Expected Pin switch clickable in AT-SPI: {pin}'
        )
    assert is_switch_on(pin, windows) is False, f'Expected Pin switch initially off: {pin}'

    return {
        'question': question,
        'options': options,
        'send': send,
        'approve': approve,
        'hold': hold,
        'reject': reject,
        'evidence': evidence,
        'pin': pin,
        'yard27_buttons': yard27_buttons,
    }


def assert_row_has_no_controls(rows, row_item):
    non_text = [
        r for r in rows
        if below(rows, r, row_item) and r.get('role') not in TEXT_ROLES
    ]
    assert not non_text, (
        f'Expected {row_item.get("name")!r} to have no control children, '
        f'saw {[(r.get("role"), r.get("name")) for r in non_text]}'
    )


def focused_nodes(rows):
    return [r for r in rows if r.get('focused') is True]


def assert_focused_is(rows, expected, label):
    focused = focused_nodes(rows)
    assert len(focused) == 1 and focused[0]['id'] == expected['id'], (
        f'Expected native focus on {label} ({expected.get("role")} {expected.get("name")!r} '
        f'id={expected["id"]}), saw {[(n.get("role"), n.get("name"), n.get("id")) for n in focused]}'
    )


def assert_focus_outside_list(rows, list_node):
    focused = focused_nodes(rows)
    assert focused, 'Expected keyboard focus to land on a control outside the list after leaving it'
    inside = [n for n in focused if n['id'] == list_node['id'] or below(rows, n, list_node)]
    assert not inside, (
        f'Expected focus outside list {LIST_NAME!r}, still focused inside: '
        f'{[(n.get("role"), n.get("name")) for n in inside]}'
    )


def assert_row_item_meta(row_item, expected_name, expected_pos, expected_size, expected_desc):
    assert row_item.get('name') == expected_name, (
        f'Expected list item {expected_name!r}, saw {row_item.get("name")!r}'
    )
    assert row_item.get('position') == expected_pos, (
        f'Expected {expected_name!r} position {expected_pos}, saw {row_item.get("position")}'
    )
    assert row_item.get('size') == expected_size, (
        f'Expected {expected_name!r} size {expected_size}, saw {row_item.get("size")}'
    )
    actual_desc = row_item.get('description') or ''
    assert actual_desc == expected_desc, (
        f'Expected {expected_name!r} description {expected_desc!r}, saw {actual_desc!r}'
    )


def check_tree(rows, phase):
    windows = is_windows_tree(rows)

    if phase == 'remove-after':
        list_node, items = find_list_and_rows(rows, expected_total=199)
        assert not any(r.get('name') == ROW0_NAME for r in items), (
            f'Row 0 must be gone after delayed removal; built items={[r.get("name") for r in items]}'
        )
        row1 = items[0]
        assert_row_item_meta(row1, ROW1_NAME, 1, 199, 'Item 1 of 199')
        assert_row_has_no_controls(rows, row1)
        assert_focused_is(rows, row1, 'list active row (Row 1 after Row 0 removal)')
        assert_status(rows, '199 rows \u00b7 Active 0 \u00b7 Row 0: Approve')
        return {'list': list_node, 'row1': row1, 'yard27_buttons': []}

    list_node, items = find_list_and_rows(rows, expected_total=200)
    row0, row1 = items[0], items[1]

    if phase == 'back-row1':
        assert_row_item_meta(row0, ROW0_NAME, 1, 200, '')
        assert_row_item_meta(row1, ROW1_NAME, 2, 200, 'Item 2 of 200')
        assert_row_has_no_controls(rows, row1)
        assert_focused_is(rows, row1, 'list active row (Row 1)')
        assert_status(rows, '200 rows \u00b7 Active 1 \u00b7 No control used')
        return {'list': list_node, 'row0': row0, 'row1': row1, 'yard27_buttons': []}

    assert_row_item_meta(row0, ROW0_NAME, 1, 200, 'Item 1 of 200')
    assert_row_item_meta(row1, ROW1_NAME, 2, 200, '')
    assert_row_has_no_controls(rows, row1)

    act_phases = {
        'act-option-2': ('200 rows \u00b7 Active 0 \u00b7 Row 0: Choose option', 'option-2'),
        'act-send-focused': ('200 rows \u00b7 Active 0 \u00b7 Row 0: Choose option', 'send'),
        'act-after-send': ('200 rows \u00b7 Active 0 \u00b7 Row 0: Send', 'send'),
        'act-approve-focused': ('200 rows \u00b7 Active 0 \u00b7 Row 0: Send', 'approve'),
        'act-after-approve': ('200 rows \u00b7 Active 0 \u00b7 Row 0: Approve', 'approve'),
    }
    if phase in act_phases:
        expected_status, target_key = act_phases[phase]
        ctrl = inspect_row0_controls(
            rows, row0, send_enabled=True, option2_selected=True, windows=windows
        )
        assert_status(rows, expected_status)
        target = ctrl['options'][1] if target_key == 'option-2' else ctrl[target_key]
        assert_focused_is(rows, target, f'Row 0 {target.get("name")}')
        assert row0.get('focused') is False and list_node.get('focused') is False, (
            'Focused row control must own native focus itself, not the list or list item'
        )
        return {'list': list_node, 'row0': row0, 'row1': row1, **ctrl}

    ctrl = inspect_row0_controls(
        rows, row0, send_enabled=False, option2_selected=False, windows=windows
    )
    assert_status(rows, '200 rows \u00b7 Active 0 \u00b7 No control used')

    if phase == 'tree':
        find_outside_button(rows, list_node, REMOVE_BUTTON_NAME, windows)
        find_outside_button(rows, list_node, REBUILD_BUTTON_NAME, windows)
        return {'list': list_node, 'row0': row0, 'row1': row1, **ctrl}

    if phase == 'list-row0':
        assert_focused_is(rows, row0, 'list active row (Row 0)')
        return {'list': list_node, 'row0': row0, 'row1': row1, **ctrl}

    control_focus_phases = {
        'tab-option-1': ('Option 1', ctrl['options'][0]),
        'tab-approve': ('Approve', ctrl['approve']),
        'tab-hold': ('Hold', ctrl['hold']),
        'tab-evidence': ('Open evidence', ctrl['evidence']),
        'tab-pin': ('Pin', ctrl['pin']),
    }
    if phase in control_focus_phases:
        label, target = control_focus_phases[phase]
        assert_focused_is(rows, target, f'Row 0 {label}')
        assert row0.get('focused') is False and list_node.get('focused') is False, (
            'Focused row control must own native focus itself, not the list or list item'
        )
        return {'list': list_node, 'row0': row0, 'row1': row1, **ctrl}

    if phase == 'tab-left-list':
        assert_focus_outside_list(rows, list_node)
        return {'list': list_node, 'row0': row0, 'row1': row1, **ctrl}

    raise AssertionError(f'Unknown list-row-controls phase {phase!r}')


def remove_plan(rows):
    """Compute pre-click target coordinates for rowctl-remove while Approve is focused."""
    windows = is_windows_tree(rows)
    info = check_tree(rows, 'tab-approve')
    remove_btn = find_outside_button(rows, info['list'], REMOVE_BUTTON_NAME, windows)
    approve_btn = info['approve']
    rb = valid_bounds(remove_btn)
    ab = valid_bounds(approve_btn)
    assert rb, f'Missing bounds for {REMOVE_BUTTON_NAME!r}: {remove_btn}'
    assert ab, f'Missing bounds for Row 0 Approve: {approve_btn}'
    return {
        'remove_x': rb[0] + rb[2] // 2,
        'remove_y': rb[1] + rb[3] // 2,
        'approve_x': ab[0] + ab[2] // 2,
        'approve_y': ab[1] + ab[3] // 2,
        'detail': (
            f'click {REMOVE_BUTTON_NAME!r} ({rb[0] + rb[2] // 2},{rb[1] + rb[3] // 2}) '
            f'then Row 0 Approve ({ab[0] + ab[2] // 2},{ab[1] + ab[3] // 2})'
        ),
    }


def option2_target(rows):
    """Return center coordinates of Row 0 Option 2 radio button."""
    info = check_tree(rows, 'tree')
    opt2 = info['options'][1]
    b = valid_bounds(opt2)
    assert b, f'Missing bounds for Row 0 Option 2: {opt2}'
    return {
        'x': b[0] + b[2] // 2,
        'y': b[1] + b[3] // 2,
        'detail': f'click Row 0 Option 2 at ({b[0] + b[2] // 2},{b[1] + b[3] // 2}) [bounds={b}]',
    }


def load_trace(directory):
    logs = Path(directory) / 'home/logs'
    assert lifecycle_paths(logs), f'Missing lifecycle trace at {logs / "lifecycle.jsonl"}'
    rows = []
    for raw in iter_lifecycle_lines(logs):
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def scan_privacy(directory, rows):
    """Fail if any virtual-list log group/line or diagnostic log leaks a control id or label."""
    groups = [r for r in rows if r.get('kind') == 'group-start']
    lines = [r for r in rows if r.get('kind') == 'line']
    group_by_id = {g['id']: g for g in groups}

    vlist_chunks = []
    for g in groups:
        if str(g.get('name') or '').startswith('virtual-list'):
            vlist_chunks.append(('group-start ' + g['name'], json.dumps(g.get('fields') or {}, ensure_ascii=False)))
    for l in lines:
        gname = str(group_by_id.get(l.get('group'), {}).get('name') or '')
        target = str(l.get('target') or '')
        if gname.startswith('virtual-list') or 'virtual_list' in target:
            payload = (
                str(l.get('message') or '')
                + ' '
                + json.dumps(l.get('fields') or {}, ensure_ascii=False)
            )
            vlist_chunks.append((f'line {gname or target}', payload))

    logs_dir = Path(directory) / 'home/logs'
    for log_name in ('yard.log', 'yard.log.old'):
        p = logs_dir / log_name
        if p.is_file():
            for lineno, raw in enumerate(p.read_text(encoding='utf-8-sig', errors='replace').splitlines(), 1):
                vlist_chunks.append((f'{log_name}:{lineno}', raw))

    label_patterns = [
        (label, re.compile(r'(?<![A-Za-z0-9])' + re.escape(label) + r'(?![A-Za-z0-9])', re.IGNORECASE))
        for label in FORBIDDEN_LABELS
    ]
    for source, text in vlist_chunks:
        if FORBIDDEN_ID_PREFIX in text.casefold():
            raise AssertionError(
                f'Control id leaked in {source}: found {FORBIDDEN_ID_PREFIX!r} in {text!r}'
            )
        for label, pattern in label_patterns:
            if pattern.search(text):
                raise AssertionError(
                    f'Control/row label leaked in {source}: found {label!r} in {text!r}'
                )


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
    scan_privacy(directory, rows)

    groups = [r for r in rows if r.get('kind') == 'group-start']
    lines = [r for r in rows if r.get('kind') == 'line']

    def matching_groups(name, **fields):
        return [
            g for g in groups
            if g.get('name') == name
            and all(g.get('fields', {}).get(k) == v for k, v in fields.items())
        ]

    def lines_in(group_id, *, level=None, message=None):
        return [
            l for l in lines
            if l.get('group') == group_id
            and (level is None or l.get('level') == level)
            and (message is None or l.get('message') == message)
        ]

    assert matching_groups('virtual-list-tour-init'), 'Expected virtual-list-tour-init group'

    # Validate every virtual-list-control-focus and virtual-list-control-leave record schema & level.
    focus_events = []
    for g in matching_groups('virtual-list-control-focus'):
        fields = g.get('fields') or {}
        assert set(fields.keys()) == {'index', 'via'}, (
            f'virtual-list-control-focus must carry only {{index, via}}, saw {fields}'
        )
        assert isinstance(fields['index'], int) and not isinstance(fields['index'], bool), (
            f'virtual-list-control-focus index must be int, saw {fields}'
        )
        assert fields['via'] in VALID_FOCUS_VIAS, (
            f'Unexpected virtual-list-control-focus via={fields["via"]!r}'
        )
        assert lines_in(g['id'], level='DEBUG', message='list control focused'), (
            f'Expected DEBUG "list control focused" inside {g}'
        )
        assert not lines_in(g['id'], level='WARN') and not lines_in(g['id'], level='ERROR'), (
            f'Unexpected WARN/ERROR inside {g}'
        )
        focus_events.append((fields['index'], fields['via']))

    leave_events = []
    for g in matching_groups('virtual-list-control-leave'):
        fields = g.get('fields') or {}
        assert set(fields.keys()) == {'index', 'reason'}, (
            f'virtual-list-control-leave must carry only {{index, reason}}, saw {fields}'
        )
        assert isinstance(fields['index'], int) and not isinstance(fields['index'], bool), (
            f'virtual-list-control-leave index must be int, saw {fields}'
        )
        assert fields['reason'] in VALID_LEAVE_REASONS, (
            f'Unexpected virtual-list-control-leave reason={fields["reason"]!r}'
        )
        assert lines_in(g['id'], level='DEBUG', message='list control left'), (
            f'Expected DEBUG "list control left" inside {g}'
        )
        assert not lines_in(g['id'], level='WARN') and not lines_in(g['id'], level='ERROR'), (
            f'Unexpected WARN/ERROR inside {g}'
        )
        leave_events.append((fields['index'], fields['reason']))

    activations = matching_groups('virtual-list-activate')
    assert not activations, (
        f'Row activation must not occur during {case_slug}, saw {activations}'
    )

    if case_slug == 'tree':
        assert not focus_events, f'rowctl-tree should not focus row controls, saw {focus_events}'
        assert not leave_events, f'rowctl-tree should not leave row controls, saw {leave_events}'
        return

    if case_slug == 'tab':
        expected = [(0, 'tab')] * 5
        assert focus_events == expected, (
            f'Expected 5 tab virtual-list-control-focus events on row 0 (Option 1, Approve, Hold, '
            f'Open evidence, Pin), saw {focus_events}'
        )
        assert not leave_events, (
            f'Leaving the list forward after Pin should not emit virtual-list-control-leave, saw {leave_events}'
        )
        return

    if case_slug == 'back':
        assert len([e for e in focus_events if e == (0, 'tab')]) >= 5, (
            f'Expected at least 5 row-0 tab focus events in rowctl-back, saw {focus_events}'
        )
        expected_leaves = [(0, 'escape'), (0, 'arrow'), (0, 'shift-tab')]
        assert leave_events == expected_leaves, (
            f'Expected virtual-list-control-leave sequence {expected_leaves}, saw {leave_events}'
        )
        return

    if case_slug == 'act':
        expected_focus = [(0, 'click'), (0, 'tab'), (0, 'tab')]
        assert focus_events == expected_focus, (
            f'Expected virtual-list-control-focus sequence {expected_focus} '
            f'(click Option 2 -> tab Send -> tab Approve), saw {focus_events}'
        )
        assert not leave_events, f'Unexpected virtual-list-control-leave in rowctl-act: {leave_events}'
        return

    if case_slug == 'remove':
        delayed = matching_groups('virtual-list-tour-delayed-change', remove=True)
        assert len(delayed) == 1, (
            f'Expected one virtual-list-tour-delayed-change{{remove=true}}, saw {delayed}'
        )
        splices = matching_groups('virtual-list-splice', removed=1, added=0, total=199)
        assert len(splices) == 1, (
            f'Expected one virtual-list-splice{{removed=1, added=0, total=199}}, saw {splices}'
        )
        assert (0, 'tab') in focus_events and (0, 'click') in focus_events, (
            f'Expected both tab and click row-0 control focus events in rowctl-remove, saw {focus_events}'
        )
        assert (0, 'removed') in leave_events, (
            f'Expected virtual-list-control-leave{{index=0, reason="removed"}}, saw {leave_events}'
        )
        return

    raise AssertionError(f'Unknown list-row-controls case slug {case_slug!r}')


def main():
    cmd = sys.argv[1]
    if cmd == 'tree':
        rows = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
        phase = sys.argv[3]
        info = check_tree(rows, phase)
        if len(sys.argv) > 4 and sys.argv[4] == '--yard27-out':
            yard27 = info.get('yard27_buttons') or []
            if yard27:
                Path(sys.argv[5]).write_text(
                    'YARD#27: disabled button(s) ' + ', '.join(yard27)
                    + ' retained Enabled|Sensitive in AT-SPI while Action::Click was removed (n_actions=0).\n',
                    encoding='utf-8',
                )
        print(f'Verified list-row-controls tree phase={phase} ({len(rows)} nodes).')
    elif cmd == 'option2-target':
        rows = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
        print(json.dumps(option2_target(rows)))
    elif cmd == 'remove-plan':
        rows = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig'))
        print(json.dumps(remove_plan(rows)))
    elif cmd == 'trace':
        os_name = sys.argv[4] if len(sys.argv) > 4 else None
        trace_check(sys.argv[2], sys.argv[3], os_name=os_name)
        print(f'Verified list-row-controls trace for {sys.argv[3]}.')
    else:
        raise SystemExit(f'Unknown command {cmd!r}')


if __name__ == '__main__':
    main()
