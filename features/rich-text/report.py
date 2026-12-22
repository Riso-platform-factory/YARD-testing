"""Report precisely the smoke subset, retaining the full hand-test scope."""
import importlib.util
import json
from pathlib import Path

def rows(report, feature, os_name):
    rows = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in rows:
        if row['case'] == 'rich-text-links-smoke' and row['status'] == 'PASS':
            try:
                spec = importlib.util.spec_from_file_location('rich_checks', Path(__file__).with_name('checks.py'))
                checks = importlib.util.module_from_spec(spec); spec.loader.exec_module(checks)
                path = report.ROOT / row['case'] / 'linked-tree.json'
                checks.check_tree(json.loads(path.read_text(encoding='utf-8-sig')))
                row['evidence'].append(path.relative_to(report.ROOT).as_posix())
                row['detail'] += ' Native linked text checked once in ordered Group/Label/Link children.'
            except (AssertionError, OSError, ValueError, StopIteration) as error:
                row['status'] = 'FAIL'; row['detail'] += ' Native linked-text evidence: ' + str(error)
        row['detail'] += ' Smoke subset only: card title, init group, configured actions/results, feature privacy fields, and diagnostic log. See coverage.md for remaining hand tests.'
    return rows
