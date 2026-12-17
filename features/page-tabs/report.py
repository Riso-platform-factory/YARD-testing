"""Include native trees and recheck completed-process trace privacy."""
import importlib.util


def rows(report, feature, os_name):
    result = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    spec = importlib.util.spec_from_file_location('page_tabs_checks', __file__.replace('report.py', 'checks.py'))
    checks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checks)
    for row in result:
        directory = report.ROOT / row['case']
        row['evidence'].extend(p.relative_to(report.ROOT).as_posix() for p in directory.glob('*-*.json'))
        if row['case'] == 'page-tabs-trace' and row['status'] == 'PASS':
            try:
                checks.trace_check(directory)
            except (AssertionError, ValueError, OSError) as error:
                row['status'] = 'FAIL'
                row['detail'] += ' ' + str(error)
    return result

