"""Attach the cargo test log to the file-watch-tests result row."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    log = report.ROOT / "file-watch-tests.log"
    if log.is_file():
        for case in cases:
            case["evidence"].append(log.name)
    return cases
