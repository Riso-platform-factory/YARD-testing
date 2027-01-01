# Tour cards

`ui-context-menu`, `ui-form-controls`, `ui-app-menu-bar` and `ui-spot-check`
pair Linux AT-SPI or Windows UI Automation bounds with One Dark and One
Light screenshots. The topmost card heading is the title. Linux reports
headings directly. Windows matches the known title and section names on
Text or Header nodes. The check measures the title inside its own bounds
and requires smaller text in the optional hint, each visible section
heading and sampled controls. Each section heading must have a horizontal
divider, and visible text fields must have borders on all four sides.

The heading bounds plus the 16 px inset locate the start-aligned card
beside the Activity Bar when present. The check verifies its 576 px width
limit at the display scale, control containment and empty canvas on the
right. A tab list named `Cases` and its tabs count as page chrome only
when the strip ends above the card. The canvas sample and the 360 px
narrow-window right-padding check both start below that strip.

# Dev inspector

`ui-dev-inspector` runs on Linux and Windows in the debug build of `yard dev`.
It starts the English Context menu tour in a fresh case home, then presses
`Ctrl+Alt+I` twice using X11 on Linux and SendKeys on Windows.

| Screenshot | Required text | Total inspector toggles |
| --- | --- | --- |
| `inspector-before.png` | Context menu | 0 |
| `inspector-open.png` | Element inspector | 1 |
| `inspector-closed.png` | Context menu | 2 |

Each press must produce a separate `inspector-toggle` span with exactly one
DEBUG line reading `inspector toggled` in `home/logs/lifecycle.jsonl`. The
message is identical for both directions. The case keeps the screenshots
and OCR text, and rejects a visible “Element inspector” heading or “Pick
element” button before opening or after closing.

If the runner cannot send the shortcut, the case reports BLOCKED. A missing
toggle after input or a missing inspector heading fails the case.

## The Windows close button

`ui-windows-close-hover`: under the pointer the button is the system's red, `#E81120`, with a white glyph, in the light and the dark theme (`scripts/window_chrome.py`, shared with `window-bars`).
