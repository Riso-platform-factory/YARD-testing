"""Summarize #83 list-row-controls native accessibility and lifecycle trace checks."""

import importlib.util
from pathlib import Path


def rows(report, feature, os_name):
    spec = importlib.util.spec_from_file_location(
        'list_row_controls_checks', Path(__file__).with_name('checks.py')
    )
    checks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checks)
    result = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in result:
        directory = report.ROOT / row['case']
        row['evidence'].extend(
            p.relative_to(report.ROOT).as_posix() for p in sorted(directory.rglob('*.json'))
        )
        finding = directory / 'known-yard-27.txt'
        if os_name == 'linux' and finding.is_file():
            verdict = 'Behaviour passed. ' if row['status'] == 'PASS' else ''
            row['detail'] = verdict + 'Known: YARD#27 disabled AT-SPI state. ' + row['detail']
            row.setdefault('known_issues', []).append(
                {'issue': 'YARD#27', 'count': 1, 'phase': 'native observation'}
            )
            row['evidence'].append(f"{row['case']}/known-yard-27.txt")
        if row['status'] == 'PASS':
            try:
                slug = row['case'][len('rowctl-'):]
                checks.trace_check(directory, slug, os_name=os_name)
            except (AssertionError, ValueError, OSError) as error:
                row['status'] = 'FAIL'
                row['detail'] += ' ' + str(error)
    return result
