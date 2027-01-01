# data-table runner coverage

YARD `afaf751e17edb0ea82ff54ebf4aed919c8e9de51`; `DATA_TABLE_TOUR`; target `data_table_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## Row activation on Linux and Windows

`data-table-selection-open` runs on both systems. The `selection` case clicks Record 3 in Single selection. Enter must display “Opened Record 3 with Enter” and log one `table-activate` with `column=0` and `via=key`. A native double click on Record 4 must display “Opened Record 4 with a double click” and add one activation with `via=click`. A single click on Record 5 must move the active row while keeping Record 4 as the last opening and adding no activation. The runner reads the first table’s status at each step.

A person still checks opening from other columns, header sorting without activation, pointer timing, scrolling smoothness and what a screen reader announces.

## linux

- `data-table-wide-new-rows`: Clicks Record 3, records the first rendered Record row, inserts at the top three times, and requires 100003 rows with Active row: Record 3 and the same first row. Data replacement must request no reveal. Clicking Record 3 again restores focus and must request one reveal at display index 6 with Record 3 still active. Down must show Record 4 and exactly one new table reveal at display index 7.

- `data-table-wide-smoke` (`wide`): [{"trace": {"group": "table-set-rows", "fields": {}}}, {"screen": "daily counts"}]
- `data-table-selection-smoke` (`selection`): [{"trace": {"group": "table-set-rows", "fields": {}}}, {"screen": "selected"}]
- `data-table-copy-smoke` (`copy`): startup observation only; no interaction is certified.
- `data-table-empty-smoke` (`empty`): [{"screen": "Nothing to show"}, {"click": "Replace row"}, {"trace": {"group": "table-set-rows", "fields": {}}}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `data-table-wide-new-rows`: Clicks Record 3, records the first rendered Record row, inserts at the top three times, and requires 100003 rows with Active row: Record 3 and the same first row. Data replacement must request no reveal. Clicking Record 3 again restores focus and must request one reveal at display index 6 with Record 3 still active. Down must show Record 4 and exactly one new table reveal at display index 7.

- `data-table-wide-smoke` (`wide`): [{"trace": {"group": "table-set-rows", "fields": {}}}, {"screen": "daily counts"}]
- `data-table-selection-smoke` (`selection`): [{"trace": {"group": "table-set-rows", "fields": {}}}, {"screen": "selected"}]
- `data-table-copy-smoke` (`copy`): startup observation only; no interaction is certified.
- `data-table-empty-smoke` (`empty`): [{"screen": "Nothing to show"}, {"click": "Replace row"}, {"trace": {"group": "table-set-rows", "fields": {}}}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `wide` | Scroll down with the wheel, drag the vertical scrollbar to the end, scroll sideways, and press `ctrl-end` (`cmd-down` on macOS). | 100,000 rows scroll smoothly; only the visible rows are built (`trace` lines for the built range stay short after a far jump). The header moves sideways with the body and stays at the top; the last column is reachable. A wheel gesture moves one axis at a time. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `wide`, resizing | Drag a column divider in the header left and right, then double-click it; scroll sideways and drag again. | The column follows the pointer and stops at its minimum width; double-click restores it. Dragging a divider never sorts. `table-resize{column, via=drag}` and `via=reset` at `debug`. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `selection` | In each table, click a row, `shift`-click another, and `cmd`-click (`ctrl`-click elsewhere) a third. | The single table keeps one row selected. The multiple table selects the range in display order and toggles the third row. Two rows with the same name stay distinct: selecting one does not select the other. The group's status line names the selection count and the active row. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `selection`, keys | `tab` into a table, then use arrows, `pageup`/`pagedown`, `home`/`end`, `shift` with arrows, `space`, and `cmd-a`/`ctrl-a`; `tab` out and back. | Arrows move the active cell, which stays in view; `up` from the first row reaches the header. `shift` with `up`/`down` extends the selection and shrinks it when reversed; with `left`/`right` it only moves. `tab` leaves the table and coming back restores the active cell. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `selection`, sorting | Click the "Count" header three times; with the header active, press `enter`. | Ascending (arrow up), descending (arrow down), then the original order. Rows with equal counts keep their original order. Selection and the active row follow their rows. `table-sort{column, direction, rows}` at `debug`. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `copy` | Select rows (including one scrolled out of view) and press `cmd-c` (`ctrl-c`); paste into a text editor or a spreadsheet. Then right-click a selected row and choose Copy. | Tab-separated values, one line per selected row in display order, no header. Fields with tabs, line breaks, or quotes are quoted with inner quotes doubled; Unicode is kept. The menu's Copy gives the same text. `table-copy{rows, columns, via=key}` and `via=menu`; no copied text in any log line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `copy`, menu | Right-click an unselected row; press `escape`. Press `shift-f10` (or the Menu key). With nothing selected, open the menu. | The row is selected before the menu opens. `escape` returns focus to the table at the same cell. `shift-f10` opens the menu at the active cell. With nothing selected, Copy is disabled and the clipboard is unchanged. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `empty` | Look at the empty table; `tab` into it. Then the one-row table: click its headers; press "Replace row". | The empty table keeps its header and shows "Nothing to show"; the header is reachable by keyboard. In the one-row table, the fixed "Name" column has no divider and does not sort. "Replace row" replaces the active row: the table keeps working and the nearest row becomes active. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| Accessibility | Read the tree with VoiceOver (macOS), Accessibility Insights (Windows), or Accerciser (Linux). | A grid named after the table, a header row of column headers (the sorted one has its direction), rows of cells with the formatter's text, selected rows marked. The active cell's description says its position and selection; a header's says its sort state. The pinned adapters do not pass every property (see the contract); these gaps are known. | Hand: roles, properties and announcements remain |

## Reveal rule checkpoints

The new reveal case runs on Linux and Windows. Checkpoints retry fresh screenshots and OCR before sending further input, and keep the screenshots, OCR text, and parsed observations in local case evidence. The harness counts `table reveal requested` events from `yard_ui::data_table` in `app-running`. No row names or values are expected in the trace.

A person still checks the look of the scroll, smoothness during wheel and scrollbar use, and a screen reader reading the active row. The runner checks discrete rendered states, not animation or spoken announcements. Runner evidence must be collected again at this pin.
