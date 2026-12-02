"""Summarize a11y-preferences high contrast, reduced motion, and text scale checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "a11y-prefs-inactive": "Unset A11Y_PREFS_TOUR left the tour inactive.",
        "a11y-prefs-high-contrast": "Explicit high_contrast switched between One Dark, Dark High Contrast (#000000), Light High Contrast (#ffffff), and back without altering settings.json.",
        "a11y-prefs-system-hc": "Live system high-contrast toggle switched to Dark High Contrast and back to One Dark.",
        "a11y-prefs-reduce-motion": "Reduced motion kept the focused caret steady across frames and showed the toast; disabling it restored caret blinking.",
        "a11y-prefs-text-scale": (
            "Linux logged text_scale unsupported and stayed at 100%."
            if os_name == "linux"
            else "System 150% text scale grew the UI without changing ui_font_size, and text_scale=off returned to 100%."
        ),
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
