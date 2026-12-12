def rows(report, feature, os_name):
    rows = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in rows:
        row['detail'] += ' Managed-config observed accessibility and log subset only; see coverage.md for hand checks.'
    return rows
