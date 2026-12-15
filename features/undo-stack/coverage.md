# undo-stack runner coverage

YARD `0327a1a80dc06dd47319f52b4ad73b42c7385695`; `UNDO_STACK_TOUR`; target `undo_stack_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `undo-stack-list-smoke` (`list`): [{"click": "Add Item"}, {"trace": {"group": "undo-stack-edit", "fields": {"result": "recorded"}}}]
- `undo-stack-groups-smoke` (`groups`): [{"click": "Add Two Items"}, {"trace": {"group": "undo-stack-edit", "fields": {"result": "recorded"}}}]
- `undo-stack-saved-smoke` (`saved`): [{"click": "Add Item"}, {"click": "Save"}, {"trace": {"group": "undo-stack-save", "fields": {"result": "saved"}}}, {"screen": "Saved"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `undo-stack-list-smoke` (`list`): [{"click": "Add Item"}, {"trace": {"group": "undo-stack-edit", "fields": {"result": "recorded"}}}]
- `undo-stack-groups-smoke` (`groups`): [{"click": "Add Two Items"}, {"trace": {"group": "undo-stack-edit", "fields": {"result": "recorded"}}}]
- `undo-stack-saved-smoke` (`saved`): [{"click": "Add Item"}, {"click": "Save"}, {"trace": {"group": "undo-stack-save", "fields": {"result": "saved"}}}, {"screen": "Saved"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `list` | Click in the list, press "Add Item" three times, "Rename First", "Move Down", "Delete Last". Open Edit: Undo, Undo, … to the start, then Redo to the end. Then click in the text field beside the list, type, and press Undo there. | Edit shows "Undo Delete Item", "Redo Move Item" and so on, disabled at each end. The keys do the same. In the text field Undo undoes the typing only, and the list's history is untouched; with an empty text field Undo is disabled and does not reach the list. `undo-stack-edit`, `undo-stack-undo`, `undo-stack-redo` with `result`; no item name in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `groups` | Press "Add Two Items" once, then Undo. Press "Move Down" several times quickly, then Undo. Add an item, Undo, then add another item. | "Add Two Items" undoes in one step. Quick moves undo together (`result=grouped`), moves slower than 300 ms one by one. After the new item Redo is disabled: the old branch is gone. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `saved` | Add an item, press "Save", then Undo and Redo. Press "Open a Second Window" and edit there. Close a window with unsaved changes. | The card says Saved after Save, Unsaved after Undo, Saved again after Redo; the window's edited marker follows. The second window has its own history and its own Undo. Closing with unsaved changes asks to save (`undo-stack-save` with `begun` and `saved`). | Partial: startup and only the configured actions above; all other expectations remain hand checks |
