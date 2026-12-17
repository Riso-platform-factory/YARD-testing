import importlib.util
import json
from pathlib import Path


spec = importlib.util.spec_from_file_location('managed_report_checks', Path(__file__).with_name('checks.py'))
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


def rows(report, feature, os_name):
    rows = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in rows:
        if os_name == 'linux':
            for view, title in (('Appearance', 'Mode'), ('Network', 'Proxy'), ('General', 'Automatic updates')):
                snapshot = report.ROOT / row['case'] / (view + '.json')
                if not snapshot.is_file():
                    continue
                try:
                    nodes = list(checks.walk(json.loads(snapshot.read_text(encoding='utf-8-sig'))))
                except (OSError, ValueError, KeyError, TypeError):
                    continue  # Unreadable evidence cannot establish this finding.
                matches = [n for n in nodes if n.get('name') == title
                           and checks.MANAGED in n.get('description', '')]
                if len(matches) == 1 and checks.missing_linux_value(matches[0]):
                    # Preserve any other failure and never promote this case to PASS.
                    row['status'] = 'FAIL'
                    row['detail'] = checks.LINUX_VALUE_FINDING + ' ' + row['detail']
                    evidence = f"{row['case']}/{view}.json"
                    if evidence not in row['evidence']:
                        row['evidence'].append(evidence)
        row['detail'] += ' Managed-config observed accessibility and log subset only; see coverage.md for hand checks.'
    return rows
