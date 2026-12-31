"""Read declarative tour steps and check only the observed operation trace.

This never writes application state or manufactures lifecycle evidence.
"""
import argparse
import json
import sys
from pathlib import Path
import time
SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from case_errors import JobFailureTrace
from logs import diagnostic_paths, iter_lifecycle_lines, lifecycle_paths


def check(home, spec, after=0):
    logs = home / 'logs'
    deadline = time.monotonic() + 15
    while True:
        records = []
        for line in iter_lifecycle_lines(logs):
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                break  # A live writer may be finishing its final record.
        groups = {r['id']: r for r in records if r['kind'] == 'group-start'}
        starts = {r['id']: i for i, r in enumerate(records, 1) if r['kind'] == 'group-start'}
        matches = []
        for index, row in enumerate(records, 1):
            completed = spec.get('completed', False)
            group = groups.get(row.get('id') if completed else row.get('group'))
            if row['kind'] != ('group-end' if completed else 'line') or not group:
                continue
            if index <= after:
                continue
            if group['name'] == spec['group']:
                if any(str(group['fields'].get(k)) != str(v)
                       for k, v in spec.get('group_fields', {}).items()):
                    continue
                if completed and row.get('outcome') != 'success':
                    continue
                if completed and starts[group['id']] <= after:
                    continue
                fields = row.get('fields', {})
                if any(k not in fields for k in spec.get('required_fields', [])):
                    continue
                if spec.get('closed') and not any(
                    end['kind'] == 'group-end' and end.get('id') == group['id']
                    and end.get('outcome') == 'success' for end in records
                ):
                    continue
                if spec.get('closed') and starts[group['id']] <= after:
                    continue
                if all(str(fields.get(k)) == str(v) for k, v in spec.get('fields', {}).items()):
                    matches.append(row)
        if len(matches) >= spec.get('minimum', 1):
            print('Observed operation:', spec['group'], spec.get('fields', {}))
            return
        if time.monotonic() >= deadline:
            raise SystemExit('Missing operation result: ' + spec['group'])
        time.sleep(.2)


def privacy(home, manifest, case_name=None):
    logs = home / 'logs'
    groups = {}
    forbidden = {'text', 'word', 'suggestion', 'url', 'path', 'paths',
                 'file_name', 'filename', 'printer', 'title', 'chord', 'token',
                 'event_id', 'event_name', 'data', 'headers', 'close_reason'}
    prefixes = tuple(manifest['privacy_groups'])
    job_trace = JobFailureTrace(case_name)
    for log in diagnostic_paths(logs):
        content = log.read_text(encoding="utf-8-sig", errors='replace')
        if any(marker in content for marker in manifest.get('private_markers', [])):
            raise SystemExit('Fixture content leaked in diagnostic log')
    if not lifecycle_paths(logs):
        raise SystemExit(f'Missing lifecycle trace under {logs}')
    for raw in iter_lifecycle_lines(logs):
        row = json.loads(raw)
        if row['kind'] == 'group-start':
            groups[row['id']] = row
        group = row if row['kind'] == 'group-start' else groups.get(row.get('group'))
        if group and group['name'].startswith(prefixes):
            expected_job_error = job_trace.observe(group, row)
            if row.get('level') == 'ERROR':
                if not expected_job_error:
                    raise SystemExit('Unexpected ERROR in observed feature group')
            if forbidden.intersection(row.get('fields', {})):
                raise SystemExit('Private field in feature operation; inspect local evidence')
            for marker in manifest.get('private_markers', []):
                if marker in raw:
                    raise SystemExit('Fixture content leaked in feature operation')
    if job_trace.problems():
        raise SystemExit('; '.join(job_trace.problems()))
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
    manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    case = manifest['runner'][args.case]
    if args.operation == 'check':
        spec = case['steps'][args.step]['trace'] if args.step is not None else json.loads(args.spec)
        check(args.home, spec, args.after)
    elif args.operation == 'privacy':
        privacy(args.home, manifest, args.case)
    elif args.operation == 'steps':
        for step in case.get('steps', []):
            kind, value = next(iter(step.items()))
            print(kind + '\t' + (json.dumps(value, separators=(',', ':')) if isinstance(value, dict) else value))
    else:
        print(case.get(args.operation, manifest.get(args.operation, '')))


if __name__ == '__main__':
    main()
