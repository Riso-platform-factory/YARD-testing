"""Validate live adapter snapshots and application logs, never generate evidence."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import display_text

MANAGED = 'Managed by your organization'
LINUX_VALUE_FINDING = (
    'YARD finding: managed row value is not exposed over AT-SPI for Group/GenericContainer '
    '(accesskit_atspi_common 0.19.1 node.rs: attributes, supports_text, supports_value, '
    'current_value; accesskit_consumer 0.38.0 text.rs: supports_text_ranges). '
    'A screen reader cannot read the effective value; see coverage.md.'
)


def walk(node):
    yield node
    for child in node['children']:
        yield from walk(child)


def missing_linux_value(row):
    return (row.get('role') in ('panel', 'section') and row.get('value') == ''
            and MANAGED in row.get('description', '') and not row.get('children'))


def tree_check(root, case, view, policies):
    nodes = list(walk(root))
    if view in ('card', 'refusal'):
        # AccessKit headings are AT-SPI headings and UIA Text controls.
        # Match public roles/names; no application node id is part of the contract.
        assert any(n.get("role") in ("heading", "ControlType.Text", "ControlType.Header")
                   and n.get("name") == "Managed configuration" for n in nodes), "Missing accessible card title"
        # Role::Status maps to AT-SPI StatusBar and UIA StatusBar. Its name
        # carries the announcement, even when AT-SPI has no Text interface.
        readable = [n.get("name", "") for n in nodes
                    if n.get("role") in ("status bar", "ControlType.StatusBar")]
        text = '\n'.join(readable)

        if case == 'locked':
            assert all(s in text for s in ('theme:', 'network:', 'dark', policies['ProxyUrl'])), 'Missing locked card values'
            assert text.count(MANAGED) >= 2, 'Missing card locks'
            if view == 'refusal':
                assert any('. ' + MANAGED in name for name in readable), 'Missing refused-change card status'
        elif case == 'invalid':
            assert 'Refused: ThemeMode. Unknown names: 1. Applied: AutomaticUpdates, ProxyUrl.' in readable, 'Missing refusal/applied summary'
        else:
            assert 'Automatic updates off by policy; updater did not start.' in readable, 'Missing updates card result'
        return
    title, value = {'Appearance': ('Mode', 'Dark'), 'Network': ('Proxy', policies.get('ProxyUrl')),
                    'General': ('Automatic updates', 'Off')}[view]
    rows = [n for n in nodes if n['name'] == title and MANAGED in n['description']]
    assert len(rows) == 1, 'Missing or ambiguous managed row: ' + title
    row = rows[0]
    assert not missing_linux_value(row), LINUX_VALUE_FINDING
    # YARD#43 exposes managed values as a direct AccessKit Label child.
    # Static Linux labels speak through Text; UIA uses Name or TextPattern.
    labels = [n for n in row['children']
              if n.get('role') in ('label', 'ControlType.Text')]
    assert len(labels) == 1, 'Missing or ambiguous managed value Label child'
    assert display_text(labels[0]) == value, 'Incorrect managed effective value'
    assert not any(n['editable'] or n['action'] or 'reset' in n['name'].lower()
                   for n in walk(row)), 'Managed row exposes an edit/reset action'
    assert not any(n['name'].lower() in (title.lower(), 'reset ' + title.lower()) and
                   (n['editable'] or n['action']) for n in nodes if n is not row), 'Detached managed edit/reset control'
    if view == 'Appearance':
        assert any(n['name'] == 'Ui font size' and n['editable'] and n['enabled']
                   for n in nodes), 'Unmanaged sibling is not editable'


def logs_check(home, case, policies, os_name=None):
    from logs import read_lifecycle_text
    from results import diagnostic_check

    logs = home / 'logs'
    trace_text = read_lifecycle_text(logs)
    records = [json.loads(line) for line in trace_text.splitlines() if line.strip()]
    diagnostic = list(logs.glob('*.log*'))
    assert diagnostic, 'Missing product diagnostic log'
    detail, failed, _, restarts, _ = diagnostic_check(
        'managed-config-' + case, os_name or ('windows' if os.name == 'nt' else 'linux'),
        None, (), check_trace_errors=True, home=home,
    )
    assert not failed and not restarts, detail
    contents = [trace_text] + [p.read_text(encoding="utf-8-sig", errors='replace') for p in diagnostic]
    contents += [p.read_text(encoding="utf-8-sig", errors='replace') for p in
                 (home.parent / 'stdout.log', home.parent / 'stderr.log') if p.is_file()]
    # Inspect every application line, including startup groups outside this tour.
    markers = []
    for name, value in policies.items():
        if name not in ('ThemeMode', 'ProxyUrl', 'AutomaticUpdates'):
            markers.append(name)
        if isinstance(value, str):
            markers.append(value)
            if name == 'ProxyUrl':
                markers.append(urlsplit(value).hostname)
    for content in contents:
        for marker in markers:
            # A theme token can also be part of an element id such as field:theme.dark.
            # Keep host:port and URL matches independent of that identifier syntax.
            boundary = r'[\w.:-]' if marker == policies.get('ThemeMode') else r'[\w-]'
            assert not re.search(rf'(?<!{boundary}){re.escape(marker)}(?!{boundary})', content), 'Policy content leaked'
    groups = [r for r in records if r['kind'] == 'group-start' and r['name'] == 'managed-config-load']
    assert len(groups) == 1 and groups[0]['fields'] == {'source': 'file'}, 'Expected one file policy load'
    lines = [r for r in records if r['kind'] == 'line' and r.get('group') == groups[0]['id']]
    accepted, refused = {'locked': (2, 0), 'invalid': (2, 2), 'updates': (1, 0)}[case]
    expected = dict(accepted=accepted, refused=refused, outcome='loaded')
    assert any(r.get('fields') == expected for r in lines), 'Missing policy load counts'
    warnings = [r for r in lines if r.get('level') == 'WARN']
    diagnostic_warnings = [line for p in diagnostic for line in p.read_text(encoding="utf-8-sig", errors='replace').splitlines()
                           if re.search(r'\bWARN\b.*\bmanaged-config-load\b', line)]
    if case == 'invalid':
        # log::warn! is bridged as a message-only lifecycle line.
        assert (len(warnings) == 1 and warnings[0] in lines
                and warnings[0].get('message') == 'managed-config-load outcome=entries-refused accepted=2 refused=2'
                and warnings[0].get('fields') == {}), 'Expected one counted policy WARN in trace'
        assert len(diagnostic_warnings) == 1 and 'managed-config-load outcome=entries-refused accepted=2 refused=2' in diagnostic_warnings[0], 'Expected one counted policy WARN in diagnostic log'
    else:
        assert not warnings and not diagnostic_warnings, 'Unexpected WARN'
    if case == 'updates':
        assert not any(r['kind'] == 'group-start' and r['name'] == 'update-check' for r in records), 'Updater started'
    # The full-content scan above rejects policy strings and the proxy URL/host,
    # including values in fields. A field name alone is not private content:
    # http-configure{proxy=managed} is a fixed classification. Primitive boolean
    # words are also used by unrelated lifecycle flags and cannot be banned globally.


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['tree', 'logs'])
    parser.add_argument('case', choices=['locked', 'invalid', 'updates'])
    parser.add_argument('policy', type=Path)
    parser.add_argument('evidence', type=Path)
    parser.add_argument('--view', default='card')
    args = parser.parse_args()
    policies = json.loads(args.policy.read_text(encoding="utf-8-sig"))['policies']
    if args.operation == 'tree':
        tree_check(json.loads(args.evidence.read_text(encoding='utf-8-sig')), args.case, args.view, policies)
    else:
        logs_check(args.evidence, args.case, policies)
    print('Verified managed-config ' + args.operation + ' ' + args.view)


if __name__ == '__main__':
    main()
