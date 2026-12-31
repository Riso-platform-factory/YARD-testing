from logs import iter_diagnostic_lines

UNAVAILABLE = "could not show file dialog: unavailable"
MIXED = "the system cannot select files and folders together; showing a folder chooser"
GPUI_ERROR = "Couldn't open file picker due to missing xdg-desktop-portal implementation"
OPEN_FLAGS = {
    "open": (True, False, False),
    "open-many": (True, False, True),
    "folders": (False, True, True),
    "mixed": (True, True, True),
    "cancel": (True, False, False),
    "no-portal": (True, False, False),
}


def trace_spec(name):
    fields = {"kind": "save" if name in {"save", "overwrite"} else "open"}
    if name in OPEN_FLAGS:
        fields.update(zip(("files", "directories", "multiple"), OPEN_FLAGS[name]))
    expected = {("file-dialog", "DEBUG", "shown", ""): 1}
    if name == "no-portal":
        expected[("file-dialog", "WARN", UNAVAILABLE, "")] = 1
        expected[("file-dialog", "INFO", "cancelled", "")] = 0
    elif name == "cancel":
        expected[("file-dialog", "INFO", "cancelled", "")] = 1
    else:
        expected[("file-dialog", "DEBUG", "chosen", "")] = 1
    if name == "mixed":
        expected[("file-dialog", "WARN", MIXED, "")] = 1
    return fields, expected


def check_dialog_logs(report, name, row):
    logs = report.ROOT / name / "home/logs"
    diagnostics = []
    errors = []
    for line in iter_diagnostic_lines(logs):
        if GPUI_ERROR in line:
            errors.append("GPUI's file picker error appeared in the diagnostic log.")
        if "could not show file dialog:" in line:
            diagnostics.append(line.split(maxsplit=3)[1:])
    expected = [["WARN", "[yard_shell::file_dialog]", UNAVAILABLE]] if name == "no-portal" else []
    if diagnostics != expected and (diagnostics or row["interaction_status"] != "BLOCKED"):
        errors.append(f"Expected {len(expected)} unavailable WARN from yard_shell::file_dialog in yard.log, "
                      f"found {len(diagnostics)} dialog diagnostics with different count or text.")
    for number, (_, group), event in report.trace_lines(logs):
        if group["name"] != "file-dialog" or not event:
            continue
        if {"path", "paths"} & event["fields"].keys():
            errors.append(f"Unexpected path field on trace line {number}.")
        if (event["message"] in {"shown", "chosen", "cancelled", UNAVAILABLE, MIXED}
                and event["target"] != "yard_shell::file_dialog"):
            errors.append(f"Unexpected file-dialog target on trace line {number}.")
    if errors:
        row["status"] = "FAIL"
        row["detail"] += " " + " ".join(errors)


def rows(report, feature, os_name):
    names = feature["cases"][os_name]
    cases = []
    for name in names:
        row = report.read_case(name, os_name)
        check_dialog_logs(report, name, row)
        cases.append(row)
    return [*cases, report.trace_check(names, "file-dialog-trace", feature, os_name, trace_spec)]
