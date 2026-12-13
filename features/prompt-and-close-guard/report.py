def rows(report, feature, os_name):
    rows = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in rows:
        row['detail'] += ' Observed prompt/export subset; two-window revision and remaining manual cases are in coverage.md.'
    return rows
