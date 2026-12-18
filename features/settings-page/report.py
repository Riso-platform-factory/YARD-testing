def rows(report, feature, os_name):
    rows = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in rows:
        directory = report.ROOT / row['case']
        for path in [*(directory / 'home/logs').glob('*'),
                     directory / 'stdout.log', directory / 'stderr.log']:
            if path.is_file() and any(marker in path.read_text(encoding="utf-8-sig", errors='replace')
                                      for marker in feature['private_markers']):
                row['status'] = 'FAIL'
                row['detail'] += ' Search fixture leaked in application logs.'
        row['evidence'].extend(path.relative_to(report.ROOT).as_posix()
                               for path in directory.glob('*-*.json'))
    return rows
