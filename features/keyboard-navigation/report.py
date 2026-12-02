"""Summarize keyboard-navigation focus, ring, modal, and composite checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "kbnav-inactive": "Unset KEYBOARD_NAV_TOUR left the tour inactive.",
        "kbnav-controls": "Tab/Shift+Tab walked all enabled controls, skipped Disabled, drew focus rings only on keyboard focus with no size shift, and Space/Enter activated each control.",
        "kbnav-dropdown": "Arrows, Home/End, and Space selected in the dropdown, and Tab closed it with focus and ring back on the trigger.",
        "kbnav-modal": "Modal trapped Tab/Shift+Tab with wrapping, kept empty modal focused, and restored launcher focus and ring on Escape.",
        "kbnav-palette-and-settings": "Command palette kept focus in Command on Tab/Shift+Tab, and Settings traversed distinct controls with Tab.",
        "kbnav-composites": "Tab bar, list, and toolbar obeyed single-stop/roving-arrow and per-button Tab rules without leaking text input arrows.",
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
