"""Report precisely the smoke subset, retaining the full hand-test scope."""
def rows(report, feature, os_name):
    rows = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in rows:
        if row['case'] == 'virtual-list-chat-follow':
            row['detail'] += ' Chat following checks use rendered status and lifecycle transitions. See coverage.md for hand checks.'
            continue
        row['detail'] += (' Reveal checkpoints: rendered status/viewport and lifecycle checks; see coverage.md for remaining hand tests.' if row['case'] == 'virtual-list-large-keys-reveal' else ' Smoke subset only: card title, init group, configured actions/results, feature privacy fields, and diagnostic log. See coverage.md for remaining hand tests.')
    return rows
