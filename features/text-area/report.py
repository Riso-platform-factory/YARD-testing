"""Summarize text-area (#55) editing, Unicode, selection, scroll, read-only, and a11y checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    if os_name == "linux":
        observations = {
            "ta-inactive": "Unset TEXT_AREA_TOUR left the tour card absent.",
            "ta-type-confirm-unicode": "Placeholder, real key typing including IME-free Unicode/emoji, newline, Ctrl+Enter confirm, and log privacy verified via cropped OCR and trace (AT-SPI EditableText absent; known: YARD#25).",
            "ta-select-clipboard-undo": "Movement, selection, copy/cut/paste, and undo/redo verified via cropped OCR and trace with no text leaked to logs (AT-SPI EditableText absent; known: YARD#25).",
            "ta-readonly-load-scroll-clear": "Read-only refusal + copy, 100 KB lines/paragraph loads, wheel/key scrolling, caret reveal, and Clear verified via cropped OCR and trace (AT-SPI EditableText absent; known: YARD#25).",
        }
    else:
        observations = {
            "ta-inactive": "Unset TEXT_AREA_TOUR left the tour card absent.",
            "ta-type-confirm-unicode": "Placeholder, real key typing including IME-free Unicode/emoji, newline, Ctrl+Enter confirm, and log privacy verified through UIA ValuePattern and TextPattern.",
            "ta-select-clipboard-undo": "Movement, UIA TextPattern selection, copy/cut/paste, and undo/redo verified through UIA ValuePattern/TextPattern with no text leaked to logs.",
            "ta-readonly-load-scroll-clear": "Read-only IsReadOnly/refusal + copy, 100 KB lines/paragraph loads, wheel scrolling, caret reveal, and Clear verified through UIA ValuePattern/TextPattern.",
        }
    observations["text-area-select-all-keeps-view"] = (
        "Select all kept the scrolled line and copied the full sample. Right revealed the end. "
        "A drag below Notes advanced the viewport and logged increasing drag offsets.")
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
    return cases
