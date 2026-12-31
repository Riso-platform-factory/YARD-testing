"""Judge real output after exit, using the frame's unchanged diagnostic rules."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from logs import read_lifecycle_text

ANSWERS = ('Keep Draft', 'Discard', 'Keep Open', 'Cancel Jobs and Quit', 'Wait and Quit')
DRAFT = 'runner draft 81'


def check(case, home, temporary, system):
    from results import diagnostic_check

    pocket = case == 'prompt-draft-return-discard'
    diagnostic = 'Pocket Tasks.log' if pocket else 'yard.log'
    logs = home / 'logs'
    assert (logs / diagnostic).is_file(), 'Missing real product diagnostic log'
    detail, failed, _, restarts, _ = diagnostic_check(
        case, system, None, (), True, home=home, diagnostic_log=diagnostic)
    assert not failed and not restarts, detail
    content = read_lifecycle_text(logs)
    records = [json.loads(line) for line in content.splitlines() if line.strip()]
    groups = {r['id']: r for r in records if r['kind'] == 'group-start'}

    def named(name):
        return [r for r in groups.values() if r['name'] == name]

    def events(group):
        return [r for r in records if r['kind'] == 'line' and r.get('group') == group['id']]

    prompts = named('prompt')
    assert prompts, 'No actual prompt recorded'
    forbidden = {'path', 'paths', 'file_name', 'filename', 'text', 'title', 'detail', 'message'}
    for row in records:
        group = row if row['kind'] == 'group-start' else groups.get(row.get('group'))
        if not group:
            continue
        if group['name'] == 'prompt':
            raw = json.dumps(row)
            assert not any(answer in raw for answer in ANSWERS), 'Prompt logged answer text'
            assert not forbidden.intersection(row.get('fields', {})), 'Prompt logged private fields'
            answer = row.get('fields', {}).get('answer')
            assert answer is None or type(answer) is int, 'Prompt answer is not an index'
        if group['name'].startswith(('job-', 'pdf-export')):
            assert not forbidden.intersection(row.get('fields', {})), 'Export/job logged private fields'

    contents = [content] + [p.read_text(encoding="utf-8-sig", errors='replace') for p in logs.glob('*.log*')]
    for text in contents:
        assert DRAFT not in text, 'Draft leaked in application logs'
        assert 'yard-pdf-' not in text and '.pdf' not in text, 'Export path/file name leaked'
        for line in text.splitlines():
            if 'prompt' in line:
                assert not any(answer in line for answer in ANSWERS), 'Prompt answer text in logs'

    if pocket:
        assert len(prompts) == 2, 'Expected fresh close prompt after Return kept the draft'
        assert all(p['fields'].get('default') == 0 for p in prompts), 'Keep Draft is not the default'
        for prompt, answer in zip(prompts, (0, 1)):
            assert any(r.get('fields', {}).get('answer') == answer for r in events(prompt)), 'Wrong prompt answer'
        databases = list(home.rglob('data.sqlite'))
        assert len(databases) == 1, 'Missing or ambiguous application database'
        with sqlite3.connect(databases[0].resolve().as_uri() + '?mode=ro', uri=True) as db:
            assert db.execute('SELECT COUNT(*) FROM "tasks.items"').fetchone()[0] == 0, 'Draft was submitted'
        return

    exports = named('pdf-export')
    assert len(prompts) == 1, 'Expected one jobs prompt during this export'
    assert len(exports) == 1, 'Expected one export'
    export = exports[0]
    wanted = 'cancelled' if case.endswith('cancel') else 'saved'
    results = [r for r in events(export) if r.get('message') == 'export finished']
    assert len(results) == 1 and results[0]['fields'].get('result') == wanted, 'Export did not settle as expected'
    if wanted == 'saved':
        assert results[0]['fields'].get('pages') == 9, 'Wrong exported page count'
    for name in ('job-submit', 'job-run', 'job-quit-check'):
        assert named(name), 'Missing ' + name
    assert any(g['fields'].get('operation') == 'pdf-export' for g in named('job-submit')), 'Export not submitted as a job'
    runs = [g for g in named('job-run') if g['fields'].get('operation') == 'pdf-export']
    assert len(runs) == 1 and any(r.get('message') == 'finished' for r in events(runs[0])), 'Export job did not finish'
    # Correlate the observable job lifetime and quit check with this export.
    index = {id(row): i for i, row in enumerate(records)}
    assert index[id(export)] < index[id(results[0])], 'Result predates export'
    assert index[id(runs[0])] < index[id(named('job-quit-check')[0])] < index[id(results[0])], 'Quit did not overlap export job'
    if case.endswith('cancel'):
        assert named('job-cancel'), 'Cancel did not reach the job'
    # Span::record updates are not serialized by the pinned lifecycle layer.
    # The prompt's answer event is observable; do not invent a quit-group field.
    expected_answer = {'cancel': 1, 'wait': 2, 'keep': 0}[case.rsplit('-', 1)[1]]
    assert any(r.get('fields', {}).get('answer') == expected_answer
               for g in prompts for r in events(g)), 'Wrong jobs prompt answer'
    assert any(r.get('fields', {}).get('outcome') == ('kept-open' if case.endswith('keep') else 'quit')
               for g in named('job-quit-check') for r in events(g)), 'Wrong quit outcome'
    folders = [p for p in temporary.iterdir() if p.is_dir() and p.name.startswith('yard-pdf-')]
    assert len(folders) == 1, 'Missing or ambiguous tour output folder'
    folder = folders[0]
    assert not any(p.name.startswith('.yard-pdf-') for p in folder.rglob('*')), 'Export staging remains'
    pdfs = list(folder.rglob('*.pdf'))
    if wanted == 'cancelled':
        assert not pdfs, 'Cancelled export published a PDF'
    else:
        assert len(pdfs) == 1 and pdfs[0].read_bytes().startswith(b'%PDF-'), 'Missing saved PDF'
    # Persist a path-free inventory beside the OS evidence.
    (temporary.parent / 'export-output.json').write_text(json.dumps({
        'pdf_count': len(pdfs), 'staging_count': 0, 'result': wanted}) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('case')
    parser.add_argument('home', type=Path)
    parser.add_argument('temporary', type=Path)
    parser.add_argument('system', choices=('linux', 'windows'))
    args = parser.parse_args()
    check(args.case, args.home, args.temporary, args.system)
    print('Verified real prompt/export output and shared diagnostics')
