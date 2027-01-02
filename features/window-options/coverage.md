# window-options runner coverage

YARD `514f625a757d380f9e56137d77ecde3bd0c5030d`; `WINDOW_OPTIONS_TOUR`; target `window_options_tour`.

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

- `window-restart-windowed` checks that the native window stays windowed
  at its original position and size. On Linux it also compares the measured
  client size with `window.json` at each exit.
- `window-restart-maximized` records the normal placement before maximizing
  through the OS in A. It requires both X11 maximization flags or Win32
  `IsZoomed` on all three observations. The saved restore rectangle must
  stay equal to the pre-maximize rectangle. Windows also checks the native
  restore rectangle from `GetWindowPlacement`. X11 has no equivalent
  standard property, so that check uses the saved normal bounds. The
  Linux exception below covers a window that reopens at screen size
  without the maximize flags.

`window-restart.json` records the OS state and rectangles before each Quit,
the complete `data/window.json` after each exit, and each launch's
`window-bounds-restore` group and events. B and C must report `restored`
with the saved state and display UUID. The session file stays in place as
on a normal restart, so session placement can take precedence over
`window.json`. Linux also records the session's main-window bounds and
display at each exit to show which size the next launch can use.
The range of each x, y, width and height across all runs may be at most
one logical pixel. Native measurements use the X11 runner's 1× scale or
the Windows DPI scale. Windows captures outer and client rectangles in
screen coordinates and the restore rectangle in workspace coordinates.
The Windows check reads piped JSON with or without a UTF-8 byte order mark
and keeps Python's error output in `checks.txt`.
These cases use files created at the current pin. They do not test migration
from the previous GPUI version.

### Linux geometry and [YARD#227](https://github.com/Riso-platform-factory/YARD/issues/227)

The probe waits for `_NET_FRAME_EXTENTS` and two matching samples. It
records the X window from `xwininfo` (`x_window`), the frame including
xfwm4's decorations (`outer`), and the client area after removing GPUI's
internal shadows using `_GTK_FRAME_EXTENTS` (`client`). The two sets of
insets are recorded separately.

Linux reports **PASS (known defects)** for either of these observations
when all other checks pass.

- A windowed X window moves from (80, 64) to (0, 0) on both restarts.
- A maximized window saved at screen bounds opens windowed at (0, 0)
  on both restarts. The measured client and saved bounds must still
  match the screen on all three launches.

The report names YARD#227 and links `known-yard-227.txt`. A different
position, partial maximization, changed display, mismatched restore trace,
or size drift beyond the rounding allowance still fails. If the known
symptom and a size failure occur together, the report shows both.

In [run 52447837367](https://github.com/Riso-platform-factory/YARD-testing/actions/runs/52447837367),
the original probe measured the X window itself. Its size fell from
840 × 540 in B to 820 × 520 in C, and the final session held 800 × 500
while `window.json` still held 840 × 540. The maximized case also shrank
from 1920 × 1080 in B to 1900 × 1060 in C, with 1880 × 1040 in the
final session. That run did not record the decoration insets.

## New windows and the frame

- `window-new-inherits-active` (Linux and Windows): "New Window" (`ctrl-shift-n`) from a resized window gives a window of its size, and from a maximized one a maximized window; `window-open` says `source=active`.
- `window-frame-resize` (Linux, X11): on each of the eight edges and corners the pointer has the resize cursor and a drag resizes; a little further in, neither happens. It is BLOCKED when the window has no client-side frame or the display gives no cursor name.
- `window-decorations` (Linux, X11): runs on Xorg with `xfwm4 --compositor=on` (which supports both client-side and server-side decorations). Starts with `WINDOW_OPTIONS_TOUR=sizes` and no `settings.json`, verifies client decorations (`_MOTIF_WM_HINTS` `[2, 0, 0, 0, 0]`, non-zero `_GTK_FRAME_EXTENTS`, zero `_NET_FRAME_EXTENTS`, YARD's `Minimize`, `Maximize`, and `Close` buttons in AT-SPI), and captures `decorations-initial.png` (root window, including any WM frame). Writes `{"window": {"decorations": "server"}}` live to `<YARD_HOME>/config/settings.json`, verifies one `window-decorations` trace group (`decorations=server`, `windows=1`, DEBUG `requested`), `_MOTIF_WM_HINTS` `[2, 0, 1, 0, 0]`, zero/absent `_GTK_FRAME_EXTENTS`, non-zero `_NET_FRAME_EXTENTS` with a title bar, absence of YARD's window buttons in AT-SPI, and captures `decorations-server.png`. Writes `"client"` live, verifies a second `window-decorations` group (`decorations=client`, `windows=1`, DEBUG `requested`), restoration of the client state and buttons, and captures `decorations-client.png`. Quits cleanly and verifies zero YARD `ERROR` lines in `yard.log`. KDE on Wayland remains a hand check.
