"""Attach native trees, known-issue notes and recheck finished-process trace privacy."""
import importlib.util


def read_text(path):
    data = path.read_bytes()
    encoding = 'utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
    return data.decode(encoding, errors='replace')


def rows(report, feature, os_name):
    result = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    spec = importlib.util.spec_from_file_location('settings_groups_checks', __file__.replace('report.py', 'checks.py'))
    checks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checks)
    for row in result:
        directory = report.ROOT / row['case']
        checks_path = directory / 'checks.txt'
        if checks_path.is_file():
            for line in read_text(checks_path).splitlines():
                if line.startswith(('OS observation ', 'Known issue YARD#85:')) and line not in row['detail']:
                    row['detail'] += ' ' + line
        for path in sorted(directory.glob('*-*.json')):
            ref = path.relative_to(report.ROOT).as_posix()
            if ref not in row['evidence']:
                row['evidence'].append(ref)
        if row['case'] == 'settings-groups-trace' and row['status'] == 'PASS':
            try: checks.trace_check(directory)
            except (AssertionError, ValueError, OSError) as error:
                row['status'] = 'FAIL'
                row['detail'] += ' ' + str(error)
    return result
