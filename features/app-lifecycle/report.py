"""Summarize the observed native window and process transitions."""

def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "lifecycle-default": "The platform default closed the last window and exited.",
        "lifecycle-quit": "The explicit Quit policy closed the last window and exited.",
        "lifecycle-keep-alive": "The original process stayed windowless, reopened its last window after a second launch, and exited on Quit.",
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
