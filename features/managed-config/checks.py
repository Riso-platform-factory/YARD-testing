"""Validate live adapter snapshots and application logs, never generate evidence."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

MANAGED = 'Managed by your organization'


def walk(node):
    yield node
    for child in node['children']:
        yield from walk(child)


def tree_check(root, case, view, policies):
    nodes = list(walk(root))
    text = '\n'.join(str(n.get(k, '')) for n in nodes for k in ('name', 'value', 'description'))
    if view in ('card', 'refusal'):
        # AccessKit headings are AT-SPI headings and UIA Text controls.
        # Match public roles/names; no application node id is part of the contract.
        assert any(n.get("role") in ("heading", "ControlType.Text", "ControlType.Header")
                   and n.get("name") == "Managed configuration" for n in nodes), "Missing accessible card title"
        readable = [n.get("name", "") for n in nodes
                    if n.get("role") in ("text", "label", "static", "ControlType.Text")]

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
    title, value = {'Theme': ('Mode', 'Dark'), 'Network': ('Proxy', policies.get('ProxyUrl')),
                    'Updates': ('Automatic updates', 'Off')}[view]
    rows = [n for n in nodes if n['name'] == title and MANAGED in n['description']]
    assert len(rows) == 1, 'Missing or ambiguous managed row: ' + title
    row = rows[0]
    assert row['value'] == value, 'Incorrect managed effective value'
    assert not any(n['editable'] or n['action'] or 'reset' in n['name'].lower()
                   for n in walk(row)), 'Managed row exposes an edit/reset action'
    assert not any(n['name'].lower() in (title.lower(), 'reset ' + title.lower()) and
                   (n['editable'] or n['action']) for n in nodes if n is not row), 'Detached managed edit/reset control'
    if view == 'Theme':
        assert any(n['name'] == 'Ui font size' and n['editable'] and n['enabled']
                   for n in nodes), 'Unmanaged sibling is not editable'


def logs_check(home, case, policies):
    logs = home / 'logs'
    trace = logs / 'lifecycle.jsonl'
    records = [json.loads(line) for line in trace.read_text().splitlines()]
    diagnostic = list(logs.glob('*.log*'))
    assert diagnostic, 'Missing product diagnostic log'
    contents = [trace.read_text()] + [p.read_text(errors='replace') for p in diagnostic]
    contents += [p.read_text(errors='replace') for p in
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
        assert not re.search(r'\bERROR\b', content), 'Unexpected application ERROR'
        for marker in markers:
            assert not re.search(r'(?<![\w-])' + re.escape(marker) + r'(?![\w-])', content), 'Policy content leaked'
    groups = [r for r in records if r['kind'] == 'group-start' and r['name'] == 'managed-config-load']
    assert len(groups) == 1 and groups[0]['fields'] == {'source': 'file'}, 'Expected one file policy load'
    lines = [r for r in records if r['kind'] == 'line' and r.get('group') == groups[0]['id']]
    accepted, refused = {'locked': (2, 0), 'invalid': (2, 2), 'updates': (1, 0)}[case]
    expected = dict(accepted=accepted, refused=refused, outcome='loaded')
    assert any(r.get('fields') == expected for r in lines), 'Missing policy load counts'
    warnings = [r for r in records if r.get('level') == 'WARN']
    diagnostic_warnings = [line for p in diagnostic for line in p.read_text(errors='replace').splitlines()
                           if re.search(r'\bWARN\b', line)]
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
    # Primitive policy values are not globally forbidden (false can be an unrelated
    # lifecycle flag). Reject fields that would expose policy values instead.
    for r in records:
        assert not {'proxy', 'proxy_url', 'policy_value'}.intersection(r.get('fields', {})), 'Policy value field leaked'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['tree', 'logs'])
    parser.add_argument('case', choices=['locked', 'invalid', 'updates'])
    parser.add_argument('policy', type=Path)
    parser.add_argument('evidence', type=Path)
    parser.add_argument('--view', default='card')
    args = parser.parse_args()
    policies = json.loads(args.policy.read_text())['policies']
    if args.operation == 'tree':
        tree_check(json.loads(args.evidence.read_text(encoding='utf-8-sig')), args.case, args.view, policies)
    else:
        logs_check(args.evidence, args.case, policies)
    print('Verified managed-config ' + args.operation + ' ' + args.view)


if __name__ == '__main__':
    main()
