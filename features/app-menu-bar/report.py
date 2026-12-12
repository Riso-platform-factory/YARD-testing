"""Summarize app-menu-bar (#58) bar, pointer, keyboard, collapse, underline, trace, and a11y checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    if os_name == "linux":
        observations = {
            "amb-inactive": "Unset APP_MENU_BAR_TOUR left the tour card and tour menus absent while the production menu bar rendered yard, File, Edit, View, and Window.",
            "amb-bar-pointer-items": "Menu bar order and caption clearance, click open/close, hover switch, checked/disabled/submenu Review items, disabled Unavailable refusal, non-dragging menu press, empty title-bar drag/maximize, and trace/no-label rules verified.",
            "amb-availability-redraw-overlays": "Edit Cut/Copy/Paste disabled before focus and enabled with focus (Copy verified via paste + cropped OCR), one-overlay replacement with text menu and command palette, and live Vietnamese/English redraw verified.",
            "amb-collapse": "Narrow-window collapse into one 'Application menu' button (menu-bar-build collapsed=true) clear of caption buttons, inline 'Samples' header, and command execution ('Run Nested Sample') verified.",
            "amb-keyboard": "F10 and lone Alt tap entry with visible underlines (pixel diff), Alt+R and menu access keys, arrow/Home/End/across-menu/submenu navigation, two-step Escape, Edit->Copy focus return, Tab/F6 skipping bar, ISO_Level3_Shift AltGr non-entry, and trace privacy verified.",
            "amb-accessibility": "AT-SPI MenuBar 'Application menu', MenuItems without '&', positions, disabled action removal, and collapsed 'Application menu' -> File -> New Window path verified.",
        }
    else:
        observations = {
            "amb-inactive": "Unset APP_MENU_BAR_TOUR left the tour card and tour menus absent while the production menu bar rendered yard, File, Edit, View, and Window.",
            "amb-bar-pointer-items": "Menu bar order and right caption clearance, click open/close, hover switch, checked/disabled/submenu Review items, disabled Unavailable refusal, non-dragging menu press, empty title-bar drag/maximize, and trace/no-label rules verified.",
            "amb-availability-redraw-overlays": "Edit Cut/Copy/Paste disabled before focus and enabled with focus (Copy verified via paste + UIA ValuePattern), one-overlay replacement with text menu and command palette, and live Vietnamese/English redraw verified.",
            "amb-collapse": "Narrow-window collapse into one 'Application menu' button (menu-bar-build collapsed=true) clear of right caption buttons, inline 'Samples' header, and command execution ('Run Nested Sample') verified.",
            "amb-keyboard": "F10 and lone Alt tap entry with visible underlines (pixel diff), Alt+R and menu access keys, arrow/Home/End/across-menu/submenu navigation, two-step Escape, Edit->Copy focus return, Tab/F6 skipping bar, Ctrl+Alt AltGr non-entry, and trace privacy verified.",
            "amb-accessibility": "UIA MenuBar 'Application menu', MenuItems without '&', PositionInSet/SizeOfSet, disabled Unavailable (IsEnabled=false), ExpandCollapsePattern on enabled items, and collapsed 'Application menu' -> File -> New Window path verified.",
            "amb-windows-underlines": "SPI_SETKEYBOARDCUES=true with window re-activation drew resting access-key underlines across the menu bar, and restoring SPI_SETKEYBOARDCUES returned the setting to its original state.",
        }
    for row in cases:
        finding = report.ROOT / row['case'] / 'known-yard-27.txt'
        if os_name == 'linux' and finding.is_file():
            verdict = 'Behaviour passed. ' if row['status'] == 'PASS' else ''
            row['detail'] = verdict + 'Known: YARD#27 disabled AT-SPI state. ' + row['detail']
            row.setdefault('known_issues', []).append({'issue': 'YARD#27', 'count': 1, 'phase': 'native observation'})
            row['evidence'].append(f"{row['case']}/known-yard-27.txt")
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
