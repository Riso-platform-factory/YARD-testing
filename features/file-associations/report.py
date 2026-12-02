"""Summarize file routing and the package generator checks."""

def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    for row in cases:
        if row["case"] == "files-package" and row["status"] == "PASS":
            row["detail"] = (
                "YARD's package tests verified generated desktop and MIME entries and MIME upgrade cleanup."
                if os_name == "linux"
                else "YARD's package test verified the Inno HKCU ProgID and OpenWith entries."
            )
        if row["case"] == "files-forward" and row["status"] == "PASS":
            row["detail"] += " The second launch delivered one file to the original window."
    return cases
