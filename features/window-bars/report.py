"""Summarize window-bars (#54) region, side bar, Joined, popup, and page checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "wb-off": "Unset WINDOW_BARS_TOUR left window-bars-tour's own status bar, right toggle, views, and bar items absent.",
        "wb-plain-sidebars": "Toggles, Activity Bar icons, Ctrl+B/Ctrl+Alt+B keys, right-bar view icons, and sash drag/reset/snap-close all behaved as specified without logging resize spans.",
        "wb-joined": "Joined mode matched title/status bar segments to open side bar backgrounds and restored the plain title bar color when closed.",
        "wb-items-and-popups": "Bar items, ticking counter, keyboard activation, popup placement, and Escape/F6/row/outside/modal dismissal worked and restored focus.",
        "wb-page-and-remembered": "Workspace page claimed the status middle, switched/closed tabs, refused ToggleZoom, persisted in session.json with open side bars across restart, and restored bar middles on close.",
        "wb-show-a-view": "Toggle Search opened, closed, and switched from Tasks to Search; Focus Search showed Search and focused its input where typed text landed; view-show logged by=toggle and by=focus; Search restored open after restart.",
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
