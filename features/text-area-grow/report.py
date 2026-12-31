"""Summarize #84 text-area-grow native accessibility, screenshot/OCR, and trace checks."""

import importlib.util
from pathlib import Path


def rows(report, feature, os_name):
    spec = importlib.util.spec_from_file_location(
        'text_area_grow_checks', Path(__file__).with_name('checks.py')
    )
    checks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checks)
    result = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in result:
        directory = report.ROOT / row['case']
        row['evidence'].extend(
            p.relative_to(report.ROOT).as_posix()
            for p in sorted(directory.rglob('*.json'))
            if p.relative_to(report.ROOT).as_posix() not in row['evidence']
        )
        if row['status'] == 'PASS':
            try:
                slug = row['case'].removeprefix('grow-')
                checks.trace_check(directory, slug, os_name=os_name)
            except (AssertionError, ValueError, OSError) as error:
                row['status'] = 'FAIL'
                row['detail'] += ' ' + str(error)
    return result
