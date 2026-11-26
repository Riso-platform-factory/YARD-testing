# Add aggregate checks after the case rows, or omit this file for case rows alone.
def rows(report, feature, os_name):
    return [report.read_case(name, os_name) for name in feature["cases"][os_name]]
