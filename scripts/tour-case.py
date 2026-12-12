"""Read declarative tour steps and check only the observed operation trace.

This never writes application state or manufactures lifecycle evidence.
"""
import argparse
import json
from pathlib import Path
import time


def check(home, spec, after=0):
    path = home / 'logs/lifecycle.jsonl'
    deadline = time.monotonic() + 15
    while True:
        records = []
        for line in path.read_text().splitlines():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                break  # A live writer may be finishing its final record.
        groups = {r['id']: r for r in records if r['kind'] == 'group-start'}
        matches = []
        for index, row in enumerate(records, 1):
            group = groups.get(row.get('group'))
            if row['kind'] != 'line' or not group:
                continue
            if index <= after:
                continue
            if group['name'] == spec['group']:
                fields = row.get('fields', {})
                if all(str(fields.get(k)) == str(v) for k, v in spec.get('fields', {}).items()):
                    matches.append(row)
        if len(matches) >= spec.get('minimum', 1):
            print('Observed operation:', spec['group'], spec.get('fields', {}))
            return
        if time.monotonic() >= deadline:
            raise SystemExit('Missing operation result: ' + spec['group'])
        time.sleep(.2)


def privacy(home, manifest):
    path = home / 'logs/lifecycle.jsonl'
    groups = {}
    forbidden = {'text', 'word', 'suggestion', 'url', 'path', 'paths',
                 'file_name', 'filename', 'printer', 'title', 'chord', 'token',
                 'event_id', 'event_name', 'data', 'headers', 'close_reason'}
    prefixes = tuple(manifest['privacy_groups'])
    for log in (home / 'logs').glob('yard.log*'):
        content = log.read_text(errors='replace')
        if any(marker in content for marker in manifest.get('private_markers', [])):
            raise SystemExit('Fixture content leaked in diagnostic log')
    for raw in path.read_text().splitlines():
        row = json.loads(raw)
        if row['kind'] == 'group-start':
            groups[row['id']] = row
        group = row if row['kind'] == 'group-start' else groups.get(row.get('group'))
        if group and group['name'].startswith(prefixes):
            if row.get('level') == 'ERROR':
                raise SystemExit('ERROR in observed feature group')
            if forbidden.intersection(row.get('fields', {})):
                raise SystemExit('Private field in feature operation; inspect local evidence')
            for marker in manifest.get('private_markers', []):
                if marker in raw:
                    raise SystemExit('Fixture content leaked in feature operation')
    print('Feature operation fields contain no forbidden private fields or fixture markers.')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('manifest', type=Path)
    parser.add_argument('case')
    parser.add_argument('operation', choices=['value', 'title', 'init', 'steps', 'check', 'privacy'])
    parser.add_argument('--home', type=Path)
    parser.add_argument('--spec')
    parser.add_argument('--step', type=int)
    parser.add_argument('--after', type=int, default=0)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text())
    case = manifest['runner'][args.case]
    if args.operation == 'check':
        spec = case['steps'][args.step]['trace'] if args.step is not None else json.loads(args.spec)
        check(args.home, spec, args.after)
    elif args.operation == 'privacy':
        privacy(args.home, manifest)
    elif args.operation == 'steps':
        for step in case.get('steps', []):
            kind, value = next(iter(step.items()))
            print(kind + '\t' + (json.dumps(value, separators=(',', ':')) if isinstance(value, dict) else value))
    else:
        print(case.get(args.operation, manifest.get(args.operation, '')))


if __name__ == '__main__':
    main()
