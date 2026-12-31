"""Report smoke cases and full runner cases for documents."""


def rows(report, feature, os_name):
    rows = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in rows:
        if row['case'].endswith('-smoke'):
            row['detail'] += ' Smoke subset only: card title, init group, configured actions/results, feature privacy fields, and diagnostic log. See coverage.md for remaining hand tests.'
    return rows
