FILES = ("open", "open-many", "folders", "mixed", "save", "overwrite", "cancel")
OPEN_FLAGS = {
    "open": (True, False, False),
    "open-many": (True, False, True),
    "folders": (False, True, True),
    "mixed": (True, True, True),
    "cancel": (True, False, False),
}

def trace_spec(name):
    fields = {"kind": "save" if name in {"save", "overwrite"} else "open"}
    if name in OPEN_FLAGS:
        fields.update(zip(("files", "directories", "multiple"), OPEN_FLAGS[name]))
    expected = {("file-dialog", "DEBUG", "shown", ""): 1}
    if name == "cancel":
        expected[("file-dialog", "INFO", "cancelled", "")] = 1
    else:
        expected[("file-dialog", "DEBUG", "chosen", "")] = 1
    return fields, expected


def rows(report, feature, os_name):
    return [
        *(report.read_case(name, os_name) for name in feature["cases"][os_name]),
        report.trace_check(FILES, "file-dialog-trace", feature, os_name, trace_spec),
    ]
