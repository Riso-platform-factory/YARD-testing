"""Summarize context-menu (#57) menu, submenu, popover, text-menu, placement, focus, and a11y checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    if os_name == "linux":
        observations = {
            "cm-inactive": "Unset CONTEXT_MENU_TOUR left the tour card absent.",
            "cm-open-and-placement": "Right-click placement (normal, right-edge flip, bottom-edge flip from screenshots), Shift+F10 and Menu key open, and Actions menu button open/toggle/keys all verified.",
            "cm-keys-run-submenu": "Menu Up/Down/Home/End/type-ahead navigation skipping disabled/separator/header, Date/Name check toggle, Rename in target focus context, and Share/Mail submenu keyboard and diagonal hover verified.",
            "cm-closing-and-focus": "Closing via Escape, Tab, Shift+Tab, Run, F6, and outside click (reaching the clicked target) with focus-identity restoration and debug close reasons verified.",
            "cm-popover-and-overlays": "Preview popover (>=200px wide, placeholder, Tab/Done/Escape/focus-out), text menu above popover (Copy, Escape keeps popover and input focus, outside click closes both), and single-overlay replacement verified with no typed text leaked.",
            "cm-text-menu": "Empty-field disabled states, inside/outside selection right-click, Cut/Undo/Copy/Paste/Select All in Single-line and Multi-line text, TextField left/right padding, keyboard caret placement, and log privacy verified via cropped OCR and trace (AT-SPI EditableText absent; known: YARD#25).",
            "cm-accessibility": "AT-SPI menu, menu item, check menu item checked states, active-descendant focus movement, disabled action removal, and Preview dialog verified.",
        }
    else:
        observations = {
            "cm-inactive": "Unset CONTEXT_MENU_TOUR left the tour card absent.",
            "cm-open-and-placement": "Right-click placement (normal, right-edge flip, bottom-edge flip from screenshots), Shift+F10 and Menu key open, and Actions menu button open/toggle/keys all verified.",
            "cm-keys-run-submenu": "Menu Up/Down/Home/End/type-ahead navigation skipping disabled/separator/header, Date/Name check toggle, Rename in target focus context, and Share/Mail submenu keyboard and diagonal hover verified.",
            "cm-closing-and-focus": "Closing via Escape, Tab, Shift+Tab, Run, F6, and outside click (reaching the clicked target) with focus-identity restoration and debug close reasons verified.",
            "cm-popover-and-overlays": "Preview popover (>=200px wide, placeholder, Tab/Done/Escape/focus-out), text menu above popover (Copy, Escape keeps popover and input focus, outside click closes both), and single-overlay replacement verified with no typed text leaked.",
            "cm-text-menu": "Empty-field disabled states, inside/outside selection right-click, Cut/Undo/Copy/Paste/Select All in Single-line and Multi-line text, TextField left/right padding, keyboard caret placement, and log privacy verified through UIA ValuePattern and trace.",
            "cm-accessibility": "UIA Menu, MenuItem, disabled Delete (IsEnabled=false), MenuItemCheckBox TogglePattern states, active-descendant focus movement, and Preview dialog (AriaRole=dialog) verified.",
        }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
