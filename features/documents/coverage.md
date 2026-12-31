# documents runner coverage

YARD `ddcdbb225d59ce656c8844c5489651dae838b5f8`; `DOCUMENTS_TOUR`; target `documents_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `documents-recent-smoke` (`recent`): [{"click": "Open the first notes.note"}, {"trace": {"group": "recent-record", "fields": {}}}]
- `documents-unsaved-smoke` (`unsaved`): startup observation only; no interaction is certified.
- `documents-watch-smoke` (`watch`): [{"click": "Watch the note"}, {"click": "Change"}, {"trace": {"group": "file-watch", "fields": {}}}]
- `documents-data-smoke` (`data`): [{"click": "Use the data folder"}, {"trace": {"group": "extension-data-dir", "fields": {}}}, {"click": "Write a marker"}, {"click": "Read the marker"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `documents-recent-smoke` (`recent`): [{"click": "Open the first notes.note"}, {"trace": {"group": "recent-record", "fields": {}}}]
- `documents-unsaved-smoke` (`unsaved`): startup observation only; no interaction is certified.
- `documents-watch-smoke` (`watch`): [{"click": "Watch the note"}, {"click": "Change"}, {"trace": {"group": "file-watch", "fields": {}}}]
- `documents-data-smoke` (`data`): [{"click": "Use the data folder"}, {"trace": {"group": "extension-data-dir", "fields": {}}}, {"click": "Write a marker"}, {"click": "Read the marker"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `recent` | Press "Open the first notes.note", "Open the second notes.note" (same name, another folder), and "Open a note, then delete it". Then File → Open Recent… (on macOS also the Dock icon's menu). Choose each entry. Then Clear Recent Documents. Quit and run again with the same home before clearing to see the list kept. | The picker lists the three notes, newest first; the two `notes.note` show their parent folders. Choosing one reopens it on the card. The deleted one is removed with a short message. After Clear the picker is empty, and stays empty after a restart. `recent-record`, `recent-open` (`result` on its `debug` line), `recent-clear`; no path or file name in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `unsaved` | Type in both notes (two documents from two extensions). Close the window: press Cancel. Press "Make the next save fail", close, Save All. Close again, Save All. On another run, type, close, and Discard All. | The prompt names both notes, with Save All, Discard All, Cancel (escape is Cancel). Cancel keeps everything. A failed save keeps the window open with the note still unsaved (one `WARN`). Save All then closes. Discard All closes, and the note files keep their original bytes. `document-close-check` ends with `answer` and `outcome`; no title in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `watch` | Press "Watch the note", then "Change", "Replace (atomic save)" twice, "Delete", "Recreate", "Rename". Close the card. Then, in a new run, the same with "Watch by polling". Use `YARD_LIFECYCLE=trace` for this case to see the batches. | The status line shows each batch: Changed, Changed, Changed, Removed, Changed, then Renamed where the system pairs the rename (Linux), or Removed where it cannot (macOS, polling). Closing the card ends the watch (no more events after it). Polling shows the same within about a second. `file-watch{extension, polling}` with batch counts at `trace`; no path in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `data` | Press "Use the data folder", "Write a marker", "Read the marker". Quit, run again with the same home, read again. Quit, delete `YARD_HOME/data/extensions/ext-documents_tour`, run again. Then press "Put a file in the way" and "Use the data folder". | The folder is created on first use; the marker reads back, also after the restart. After removal it is created again, empty. A file in the way is refused with a typed reason and left untouched. `extension-data-dir` with `created` or `existing`; no path in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |

## Run 1 harness corrections

The run 1 failure audit is recorded outside this public repository. These are the final configured observations; expected content and diagnostic failures remain required.

- `documents-recent-smoke`: [{"click": "Open the first notes.note"}, {"trace": {"group": "recent-record", "fields": {}}}]
- `documents-watch-smoke`: [{"click": "Watch the note"}, {"screen": "Watching for native events"}, {"click": "Change"}, {"trace": {"group": "file-watch", "fields": {"changed": 1}}}, {"screen": "Changed"}]
- `documents-data-smoke`: [{"click": "Use the data folder"}, {"trace": {"group": "extension-data-dir", "fields": {}}}, {"click": "Write a marker"}, {"click": "Read the marker"}]

## Pin ddcdbb22 cases

- `documents-watch-folder`: `DOCUMENTS_TOUR=watch`; Watch the note, Remove the folder (Folder removed), Make the folder again (Rescan within 10 s), Change (Changed). YARD#172.
- `documents-drafts`: `DOCUMENTS_TOUR=drafts`; type until "Draft saved", Abort the app, start again with the same home (Restore and Discard with the typed text), Discard, start again (nothing offered). YARD#172.
