# dock-taskbar runner coverage

YARD `a456cde83fcc84d8bc1e879d9f56693b6b9b4e9f`; `DOCK_TASKBAR_TOUR`; target `dock_taskbar_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `dock-taskbar-badge-smoke` (`badge`): [{"click": "120"}, {"trace": {"group": "dock-badge-set", "fields": {}}}]
- `dock-taskbar-progress-smoke` (`progress`): [{"click": "Indeterminate"}, {"trace": {"group": "taskbar-progress-set", "fields": {}}}]
- `dock-taskbar-attention-smoke` (`attention`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `dock-taskbar-badge-smoke` (`badge`): [{"click": "120"}, {"trace": {"group": "dock-badge-set", "fields": {}}}]
- `dock-taskbar-progress-smoke` (`progress`): [{"click": "Indeterminate"}, {"trace": {"group": "taskbar-progress-set", "fields": {}}}]
- `dock-taskbar-attention-smoke` (`attention`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `badge` | Press "0", "1", and "120". Then close the card. | The Dock icon (macOS) or taskbar button (Windows) shows no badge, `1`, then `99+`; on Linux the launcher shows the count its own way. The card's status line says the full count and the result. Closing the card clears the badge. `dock-badge-set` ends with `result`; no count in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `progress` | Press "None", "Indeterminate", "40 %", "Error", "Paused". Turn on reduced motion (macOS: Accessibility → Display) during Indeterminate. Then close the card. | The Dock tile or taskbar button shows nothing, a moving segment (still under reduced motion), 40 %, an error look, a paused look. On Linux, Indeterminate, Error, and Paused say unavailable. Closing the card clears it. `taskbar-progress-set` with `mode`; no percentage in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `attention` | Press "Request attention in 3 seconds", then switch to another application before it fires. Press it again while it is active. Return to YARD. | The Dock icon bounces once (macOS), the taskbar button flashes a few times (Windows), or the window list marks it (X11, Wayland with a launcher). The second press says it is already active. Returning to YARD ends it. The window is never raised or focused by it. `dock-attention` with `operation`; no window title in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
