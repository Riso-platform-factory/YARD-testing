# Markdown runner coverage

YARD pin: 081702a69f67813acb4f53441e7f854110b8d956 (#86).

Both Linux AT-SPI and Windows UIA run markdown-render, markdown-select-copy,
markdown-copy-code, markdown-stream and markdown-large with fresh English homes.
The native tree is saved as tree.json, with real adapter roles and text. Linux
attributes and Windows supported heading/position/read-only properties record
what adapters expose. No adapter properties are synthesized.

Render saves a screenshot and requires a named document, headings, lists/items,
table rows/cells, links and Copy code. Selection checks exact sample fragments,
blank block separators, table tabs and absence of list markers, then records an
Escape screenshot. Code copy reaches Copy code by Tab and Enter and compares
the entire code string, including absence of a final line break. Stream waits
for the final byte-count status, final paragraph and table, saves a screenshot and requires an append
parse reason. Large copies the whole report, checks its size, continuous section
numbers and exact first/last lines. All cases check parse counts, no ERROR or
unexpected WARN, and no fixture text or URL in logs, then close all windows.
The shared case runner also cleans up processes after failures.

Manual checks remain: pointer drag across blocks, double/triple-click,
shift-click, right-click menu items, hover revealing the copy button, horizontal
scrolling of code and tables, browser link opening and refusal, screen-reader
reading/selection, larger UI fonts, and light/dark themes. Screenshots retain
visual evidence; automated tree checks do not establish visual styling.
The contract records no table navigation in either adapter, and no heading
level on macOS. Table navigation is not asserted. Native snapshots retain
available properties without requiring unsupported navigation patterns.

These drivers have unit and repository checks; native desktop execution must
run on the Linux and Windows runners. No claim of a local native pass is made.

## Native text

Linux and Windows both require native Markdown text; missing block text fails.
Stream still requires its final byte/parse status, table and Copy code button.
Large requires headings, tables and report text, then validates the copied report.
All screenshot, clipboard, cleanup, privacy and diagnostic checks remain required.
