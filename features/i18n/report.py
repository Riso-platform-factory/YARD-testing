"""Summarize localized desktop and accessibility observations."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "i18n-english": "English greeting, interpolation, and plural counts matched the rendered card.",
        "i18n-vietnamese": "Vietnamese greeting, interpolation, and counts matched the live redraw.",
        "i18n-toast": "The native accessibility tree exposed both localized dismiss names.",
        "i18n-system": "The card showed the resolved system language and then English. The system choice was saved as null.",
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
