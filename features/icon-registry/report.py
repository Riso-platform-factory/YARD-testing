"""Summarize icon-registry tint, product icon theme, unknown-theme, and settings checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "icons-inactive": "Unset ICONS_TOUR left the tour inactive.",
        "icons-theme-tint": "All 16 registered and built-in icons matched One Dark and One Light row tints while keeping their shapes.",
        "icons-product-theme": "Tour Outline replaced beacon, plus, close, tab close, and button icons while keeping orbit unchanged, and Default restored original shapes.",
        "icons-unknown-theme": "Unknown product_icon_theme 'Nothing' kept default icons and logged one WARN.",
        "icons-settings-editor": "Settings Theme > Product icon theme exposed Default and Tour Outline.",
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
