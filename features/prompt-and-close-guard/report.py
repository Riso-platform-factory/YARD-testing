def rows(report, feature, os_name):
    rows = [report.read_case(name, os_name) for name in feature['cases'][os_name]]
    for row in rows:
        finding = report.ROOT / row['case'] / 'known-yard-25.txt'
        if os_name == 'linux' and finding.is_file():
            verdict = 'Behaviour passed. ' if row['status'] == 'PASS' and not row['detail'].startswith('Behaviour ') else ''
            row['detail'] = (
                verdict
                + 'Known: YARD#25 (AT-SPI text interface absent on Linux; draft read via OCR). '
                + row['detail']
            )
            row.setdefault('known_issues', []).append(
                {'issue': 'YARD#25', 'count': 1, 'phase': 'native observation'}
            )
            ref = f"{row['case']}/known-yard-25.txt"
            if ref not in row['evidence']:
                row['evidence'].append(ref)
        row['detail'] += ' Observed prompt/export subset; two-window revision and remaining manual cases are in coverage.md.'
    return rows
