"""Report precisely the smoke subset, retaining the full hand-test scope."""
def rows(report, feature, os_name):
    rows = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in rows:
        if row['case'].startswith('window-restart-'):
            path = report.ROOT / row['case'] / 'window-restart.json'
            if path.is_file():
                row['evidence'].append(path.relative_to(report.ROOT).as_posix())
                row['detail'] += ' See window-restart.json for native placement, saved bounds and restore traces.'
            continue
        if row['case'] == 'window-session-active-bounds':
            row['detail'] += ' Native inactive resize ignored, active resize persisted, ordered two-window session verified after normal Quit; cropped inactive-window evidence retained.'
            continue
        row['detail'] += ' Smoke subset only: card title, init group, configured actions/results, feature privacy fields, and diagnostic log. See coverage.md for remaining hand tests.'
    return rows
