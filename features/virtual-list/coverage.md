# virtual-list runner coverage

YARD `61e1b45b7b48b96eb1b3fcec890427bf8e02d776`; `VIRTUAL_LIST_TOUR`; target `virtual_list_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## Chat following on Linux and Windows

`virtual-list-chat-follow` runs on both systems. The `chat` case presses **Add message** three times. With 27 messages, **Following on** and Message 26 must be visible. Wheeling up over Message 25 must show older rows, **Following paused** and **Jump to bottom**. Two more appends must leave the first visible message unchanged while the count reaches 29. **Jump to bottom** must show **Following on** and Message 28. The trace must add `virtual-list-follow{following=false}` on the wheel and a fresh `following=true` on the jump.

A person still checks resuming with End or by scrolling to the very end, growing tall rows, streaming, loading older messages, smoothness and screen reader announcements.

## linux

- `virtual-list-large-keys-reveal`: Clicks Row 0 and sends four Down keys. Row 2 is taller than the list, so two keys reach it and two scroll inside it: the rendered status must show Active 2 and Built 2.., with one reveal and two downward scrolls in the trace. Up scrolls back inside Row 2 with the same built range and no reveal.

- `virtual-list-large-smoke` (`large`): [{"click": "Middle"}, {"screen": "50000"}, {"click": "Last"}, {"screen": "99999"}, {"click": "Insert above"}, {"trace": {"group": "virtual-list-splice", "fields": {}}}, {"click": "First"}, {"screen": "Active 0"}]
- `virtual-list-chat-smoke` (`chat`): [{"click": "Add message"}, {"click": "Grow last"}, {"trace": {"group": "virtual-list-splice", "fields": {}}}]
- `virtual-list-scroll-area-smoke` (`scroll-area`): startup observation only; no interaction is certified.
- `virtual-list-empty-smoke` (`empty`): [{"click": "Remove active"}, {"trace": {"group": "virtual-list-splice", "fields": {}}}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `virtual-list-large-keys-reveal`: Clicks Row 0 and sends four Down keys. Row 2 is taller than the list, so two keys reach it and two scroll inside it: the rendered status must show Active 2 and Built 2.., with one reveal and two downward scrolls in the trace. Up scrolls back inside Row 2 with the same built range and no reveal.

- `virtual-list-large-smoke` (`large`): [{"click": "Middle"}, {"screen": "50000"}, {"click": "Last"}, {"screen": "99999"}, {"click": "Insert above"}, {"trace": {"group": "virtual-list-splice", "fields": {}}}, {"click": "First"}, {"screen": "Active 0"}]
- `virtual-list-chat-smoke` (`chat`): [{"click": "Add message"}, {"click": "Grow last"}, {"trace": {"group": "virtual-list-splice", "fields": {}}}]
- `virtual-list-scroll-area-smoke` (`scroll-area`): startup observation only; no interaction is certified.
- `virtual-list-empty-smoke` (`empty`): [{"click": "Remove active"}, {"trace": {"group": "virtual-list-splice", "fields": {}}}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `large` | Scroll with the wheel and by dragging the scrollbar; press "First", "Middle", and "Last". | 100,000 rows of one, several, and many lines scroll smoothly; the status line's built range stays short after every jump (`trace` lines for the rows built stay short too). A jump shows its row in one frame. Dragging the scrollbar never leaps over a whole region at once. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `large`, changes | Scroll to the middle; press "Insert above", then "Grow row"; `tab` into the list, move to a row, and press "Remove active". | Inserting rows above and a row above growing do not move the rows you are reading. Removing the active row makes the nearest row active, and focus stays in the list. `virtual-list-splice{removed, added, total}` at `debug`. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `large`, keys | `tab` into the list; use `up`/`down`, `pageup`/`pagedown`, `home`/`end` (and `cmd-up`/`cmd-down` on macOS, `ctrl-home`/`ctrl-end` elsewhere); press `enter` and `space`; click a row; `tab` out and back. | The active row has a focus ring and is always shown, also a row taller than the view (its top). Page keys move by the rows that were visible. `enter`, `space`, and a click activate the row: `virtual-list-activate{index, via}` at `debug`. Coming back with `tab` restores the active row. Keys do not reach the window around the list. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `chat` | Press "Add message" several times, then "Grow last"; turn on "Stream"; scroll up while it streams; press "Jump to bottom"; press "Load older". | While following, new and growing messages keep the end in view. Scrolling up stops following: the view stays put while messages arrive, and "Jump to bottom" appears; pressing it (or scrolling back to the very end, or `end`) resumes. Loading older messages does not move what you are reading. `virtual-list-follow{following}` only when following starts or stops. The scrollbar shows only while scrolling. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `scroll-area` | Scroll each area with the wheel and a trackpad, diagonally too; drag each scrollbar; scroll at an area's edge. | The two-axis area scrolls both ways, one axis per wheel event, with both scrollbars and no overlap at the corner. The horizontal area scrolls only sideways; the fitting area shows no scrollbar. At an area's edge the card itself scrolls. The status line shows each area's offset. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `empty` | Look at the empty list; `tab` into the one-row list; press "Remove active". | The empty list shows its muted text. Removing the only row leaves an empty list with no active row, and focus stays on it. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| Accessibility (with `large` and `empty`) | Read the tree with VoiceOver (macOS), Accessibility Insights (Windows), or Accerciser (Linux). | A list named after the tour with its row count; built rows as list items with their labels and positions; the active row described as "Item N of M". Rows that are not built are not in the tree. The pinned adapters do not pass every property (see the contract). | Hand: roles, properties and announcements remain |

## Run 1 harness corrections

The run 1 failure audit is recorded outside this public repository. These are the final configured observations; expected content and diagnostic failures remain required.

- `virtual-list-large-smoke`: [{"click": "Middle"}, {"screen": "50000"}, {"click": "Last"}, {"screen": "99999"}, {"click": "Insert above"}, {"trace": {"group": "virtual-list-splice", "fields": {}}}, {"click": "First"}, {"screen": "Active 0"}]
- `virtual-list-chat-smoke`: [{"click": "Add message"}, {"trace": {"group": "virtual-list-splice", "fields": {}}}, {"click": "Grow last"}, {"screen": "messages"}]
- `virtual-list-empty-smoke`: [{"click": "Remove active"}, {"trace": {"group": "virtual-list-splice", "fields": {}}}]

## Reveal rule checkpoints

The new reveal case runs on Linux and Windows. Checkpoints retry fresh screenshots and OCR before sending further input, and keep the screenshots, OCR text, and parsed observations in local case evidence. The harness enables tracing for `yard_ui::virtual_list` and `yard_ui::scroll`. It checks the active row and built range in the rendered status. No row names or values are expected in the trace.

A person still checks the look of the scroll, smoothness during wheel and scrollbar use, and a screen reader reading the active row. The runner checks discrete rendered states, not animation or spoken announcements. Runner evidence must be collected again at this pin.
