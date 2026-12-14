# system-events runner coverage

YARD `442b9145ce4f11e33c89932505d11f4915140493`; `SYSTEM_EVENTS_TOUR`; target `system_events_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `system-events-observe-smoke` (`observe`): [{"trace": {"group": "system-events-start", "fields": {}}}]
- `system-events-keep-awake-smoke` (`keep-awake`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `system-events-observe-smoke` (`observe`): [{"trace": {"group": "system-events-start", "fields": {}}}]
- `system-events-keep-awake-smoke` (`keep-awake`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `observe` | Look at the card. Then, if you can: unplug or plug the power, turn Low Power Mode (macOS) or battery saver (Windows) or power saver (Linux) on and off, turn Wi-Fi off and on, connect or disconnect a display, and put the computer to sleep yourself and wake it. | The card shows the power source, power saver, and network, each as a value, "waiting", or "unavailable", and whether sleep and display events can be observed here. Each change appears in the list of recent events (newest first, at most ten) within a second or two; after a wake the fields are read again. `system-events-start{backend}` reads each field; `system-event{kind}` only for real changes; no network or display name in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `keep-awake` | Turn **Keep awake** on, then off; turn it on again and close the card; turn it on again and quit. On macOS check Activity Monitor's "Preventing Sleep" column (or `pmset -g assertions`); on Windows `powercfg /requests`; on Linux the session's inhibitors. | The switch shows asking, then held (or unavailable). While held, the system lists the application as preventing idle sleep with the tour's reason; switching off, closing the card, and quitting each remove it. `system-keep-awake-request{extension}` ends with `result`; `system-keep-awake-release{extension}` per release; the reason text appears in no line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
