# global-shortcuts runner coverage

YARD `2aa97f4ebf7fd0232fbcf255cdc10b0ec3228023`; `GLOBAL_SHORTCUTS_TOUR`; target `global_shortcuts_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `global-shortcuts-active-smoke` (`active`): [{"click": "Register"}, {"trace": {"group": "global-shortcut-register", "fields": {"result": "registered"}}}, {"screen": "Registered"}, {"click": "Release"}, {"screen": "Not registered"}]
- `global-shortcuts-conflict-smoke` (`conflict`): startup observation only; no interaction is certified.
- `global-shortcuts-unavailable-smoke` (`unavailable`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `global-shortcuts-active-smoke` (`active`): [{"click": "Register"}, {"trace": {"group": "global-shortcut-register", "fields": {"result": "registered"}}}, {"screen": "Registered"}, {"click": "Release"}, {"screen": "Not registered"}]
- `global-shortcuts-conflict-smoke` (`conflict`): startup observation only; no interaction is certified.
- `global-shortcuts-unavailable-smoke` (`unavailable`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `active` | Choose `ctrl-alt-shift-f9` and press **Register**. Switch to another application and press the chord twice, then hold it for a second. Come back, choose `ctrl-alt-shift-f10` (the first is released, the second registered), and press the old chord once. Press **Release**. | The status reads "Registered" once the system confirms it. The press counter reads 3 after two presses and one hold (holding does not repeat). After the change the old chord no longer counts. After **Release** the status reads "Not registered" and no chord counts. `global-shortcut-register{extension, backend}` ends with `result`; `global-shortcut-unregister{…, cause=drop}` for the change and `cause=close` for **Release**; presses at `trace`. No chord in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `conflict` | Run the tour twice with two different `YARD_HOME` folders. Register `ctrl-alt-shift-f9` in the first, then in the second. Press **Release** in the first and **Register** again in the second. | The second shows "Taken by another application" (`Conflict`) and counts nothing; after the first releases, the second's retry shows "Registered" and counts presses. The refusal is an `info` with a fixed reason. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `unavailable` | Run it in a Wayland session (or any session the contract lists as unavailable) and press **Register**. | The status reads "Unavailable" with the reason ("Wayland session", "No service", …); no presses count; the **Register** button stays usable for a retry. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
