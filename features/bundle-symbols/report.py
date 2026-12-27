"""Show the observed ELF build ID or CodeView identity from each package."""


def rows(report, feature, os_name):
    return [report.read_case(name, os_name) for name in feature["cases"][os_name]]
