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
