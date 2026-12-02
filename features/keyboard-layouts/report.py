"""Summarize keyboard-layouts shortcut and layout-switch observations."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "kblayout-inactive": "Unset KEYBOARD_LAYOUT_TOUR left the tour inactive.",
        "kblayout-us": "All three US shortcuts fired their tour actions and updated the card.",
        "kblayout-switch": (
            "Layout switch verified Linux's known GPUI limit (no rebuild logged, typed characters still matched)."
            if os_name == "linux"
            else "Switching to German rebuilt bindings, punctuation followed US positions while Ctrl+Shift+Z followed German Z, same-layout did not rebuild, and switching back to US rebuilt once more."
        ),
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
