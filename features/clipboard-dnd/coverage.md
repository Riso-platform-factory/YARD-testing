# clipboard-dnd runner coverage

YARD `370c70851a01309b1f046100724cbf08fa0a3f39`; `CLIPBOARD_TOUR`; target `clipboard_dnd_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `clipboard-dnd-clipboard-smoke` (`clipboard`): [{"click": "Copy text"}, {"trace": {"group": "clipboard-write", "fields": {"result": "ok"}}}, {"click": "Paste text"}, {"trace": {"group": "clipboard-read", "fields": {"result": "ok"}}}]
- `clipboard-dnd-drop-smoke` (`drop`): startup observation only; no interaction is certified.
- `clipboard-dnd-drag-smoke` (`drag`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `clipboard-dnd-clipboard-smoke` (`clipboard`): [{"click": "Copy text"}, {"trace": {"group": "clipboard-write", "fields": {"result": "ok"}}}, {"click": "Paste text"}, {"trace": {"group": "clipboard-read", "fields": {"result": "ok"}}}]
- `clipboard-dnd-drop-smoke` (`drop`): startup observation only; no interaction is certified.
- `clipboard-dnd-drag-smoke` (`drag`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `clipboard` | Press "Copy text", then paste in another app; copy some text in another app and press "Paste text"; press "Copy image" and paste into an image editor; press "Copy files". | The text (with Vietnamese and an emoji) arrives intact; pasted text shows in the status line with its length. The image arrives on macOS and Windows; on Linux the status says images cannot be copied there. "Copy files" says file lists cannot be copied on any system with this GPUI (`TODO(clipboard-files)`). Pasting an image that is not PNG, or a very large one, is refused with a reason. `clipboard-read{kind}` and `clipboard-write{kind}` end with a `debug` result; no text, bytes, or paths in the log. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `drop` | Drag some files from the file manager over each target and drop them; drag a folder; drag a mix of a `.png` and a `.txt` onto the image-only target; press "Choose files" and "Choose folder". | While dragging, the target under the pointer lights up and says whether it will accept. "Any files" takes files; "Images only" takes `.png` and `.jpg` and refuses a mixed batch whole; "Files and folders" also takes a folder. Each target has its own status line, which names how many files arrived, or why they were refused, and is read out each time. The choosers give the same results. `file-drop{files}` with a `debug` result and no file names; the choosers log the chosen paths at `debug` in the lifecycle trace, as `file-dialogs.md` says. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `drag` | Drag an item from the left list to the right; drag one onto the board's inner column that refuses it; press `escape` during a drag; use "Move to…" from the keyboard. | A small preview follows the pointer; only the list under it lights up. Dropping moves the item; the refusing column refuses; `escape` or releasing outside cancels with nothing changed. "Move to…" moves the same way and focus stays in the window. Each result is read out, also when it repeats. `component-drag` with a `debug` result. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| Accessibility (with `drop` and `drag`) | Read the tree with VoiceOver (macOS), Accessibility Insights (Windows), or Accerciser (Linux). | Drop targets as labelled groups with their buttons; status lines announced politely; every drag has its "Move to…" alternative. | Hand: roles, properties and announcements remain |
