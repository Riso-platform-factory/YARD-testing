# window-options runner coverage

YARD `caeae9ecd5883a9e8c49a4e39cd2376f634f46d4`; `WINDOW_OPTIONS_TOUR`; target `window_options_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `window-options-sizes-smoke` (`sizes`): startup observation only; no interaction is certified.
- `window-options-fullscreen-smoke` (`fullscreen`): [{"click": "Enter full screen"}, {"trace": {"group": "window-fullscreen", "fields": {"result": "entered"}}}]
- `window-options-topmost-smoke` (`topmost`): [{"click": "Toggle always on top"}, {"trace": {"group": "window-always-on-top", "fields": {}}}]
- `window-options-titles-smoke` (`titles`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `window-options-sizes-smoke` (`sizes`): startup observation only; no interaction is certified.
- `window-options-fullscreen-smoke` (`fullscreen`): [{"click": "Enter full screen"}, {"trace": {"group": "window-fullscreen", "fields": {"result": "entered"}}}]
- `window-options-topmost-smoke` (`topmost`): [{"click": "Toggle always on top"}, {"trace": {"group": "window-always-on-top", "fields": {}}}]
- `window-options-titles-smoke` (`titles`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `sizes` | Press "Open a small window" (opens at 480 × 320, minimum 360 × 240) and "Open a large window" (opens at 3000 × 2000, minimum 400 × 300). Drag each window's corner down as far as it goes. | The small window opens at 480 × 320. The large one is fitted to the visible area of its display, with a `WARN` that gives the reason. Neither can be made smaller than its minimum. Each `window-open` group has one `debug` line with `source = window` and the size. The application's own first window has `source = default`. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `fullscreen` | Press "Enter full screen", then leave it with the key (`ctrl-cmd-f` on macOS, `f11` on Windows and Linux). Then use View → Enter Full Screen (macOS: AppKit's own View item). Quit while full screen and run again with the same `YARD_HOME`. | The window goes to the system's own full screen (on macOS its own Space) and back to the size it had before. On Windows and Linux the View item reads Exit Full Screen while full screen. Pressing the key twice quickly changes it once. After the restart it reopens full screen, and leaving it gives back the earlier size. `window-fullscreen` groups end with `result` `entered` or `exited`. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `topmost` | Press "Open a second window". In one window press "Toggle always on top", then open Window → Always on Top in each window. | The card shows the state as on, off, or unavailable. The window that is on stays above the other application windows. The menu item is checked only in the window that is on, and follows the active window (on macOS too, in the native menu). On Wayland, and on X11 without support, the item is disabled and the card says unavailable. `window-always-on-top` groups end with `result`. Nothing about it is saved: a restart opens without it. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `titles` | Press "Open a titled window" (title "Tour: Notes"), "Rename" (to "Tour: Draft"), "Blank title", and "Reset". | The second window's title bar shows its own title, then the new one; a blank title and Reset show the application's title. The first window keeps the application's title throughout. A screen reader (VoiceOver, Narrator, Orca) reads the same title as the title bar. No title appears in any log line; `window-title-set` groups carry only `window` and `own`. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
# Round 22 session bounds

Both systems open two windows, keep the second active, resize the inactive
first through X11/Win32, and check that its saved size remains unchanged.
They resize the active second window and require a changed saved size, then
use normal Quit and verify both ordered sizes after exit. A window crop is
saved. This does not test a platform refusal to create a new window.

## Saved placement across restarts

Linux and Windows run two cases for YARD#199 item 7a with `WINDOW_OPTIONS_TOUR=sizes`.
Each starts in a fresh `YARD_HOME`. Run A places the main window at (80, 64)
with size 860 × 560 through X11 or Win32, then quits with Ctrl+Q. Runs B
and C reopen the same home and quit without moving or resizing the window.
The Windows launcher skips its usual adjustment to the work area.

- `window-restart-windowed` checks the native window stays windowed at its
  original position and size.
- `window-restart-maximized` records the normal placement before maximizing
  through the OS in A. It requires both X11 maximization flags or Win32
  `IsZoomed` on all three observations. The saved restore rectangle must
  stay equal to the pre-maximize rectangle. Windows also checks the native
  restore rectangle from `GetWindowPlacement`. X11 has no equivalent
  standard property, so that check uses the saved normal bounds.

`window-restart.json` records the OS state and rectangles before each Quit,
the complete `data/window.json` after each exit, and each launch's
`window-bounds-restore` group and events. B and C must report `restored`
with the saved state and display UUID. The session file stays in place as
on a normal restart, so session placement can take precedence over
`window.json`. The case compares each source with its own baseline.
The range of each x, y, width and height across all runs may be at most
one logical pixel. Native measurements use the X11 runner's 1× scale or
the Windows DPI scale. Windows captures outer and client rectangles in
screen coordinates and the restore rectangle in workspace coordinates.
These cases use files created at the current pin. They do not test migration
from the previous GPUI version.
