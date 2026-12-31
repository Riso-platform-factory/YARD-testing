"""Attach the cargo test log to the c3-tests result row."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    log = report.ROOT / "c3-tests.log"
    if log.is_file():
        for case in cases:
            case["evidence"].append(log.name)
    return cases
