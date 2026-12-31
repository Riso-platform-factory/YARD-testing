# Text area runner coverage

YARD `fd1ae0196633d787343bfb4d098a9f165d43273a` with `TEXT_AREA_TOUR=1` and `yard_ui::text_area=trace`.

## Linux and Windows

`text-area-select-all-keeps-view` loads **100 KB (lines)**, clicks the editable **Notes** field and wheels down. Each checkpoint reads the first numbered line from a fresh field crop. Ctrl+A must leave that number unchanged. Ctrl+C must copy the byte count from the lines load event, including the final newline. Windows normalizes CRLF to LF before counting UTF-8 bytes. The runner saves only the count from the clipboard.

Right must reveal the end of the sample near Line 1849. Ctrl+Home returns to Line 1. The runner then holds a drag below the field and requires both visible progress and increasing `text area drag scroll` offsets in `app-running`. Linux uses AT-SPI, xdotool and xclip. Windows uses UI Automation, Win32 input and the clipboard sequence number.

The existing `ta-*` cases cover startup with the tour disabled, typing, confirmation, clipboard edits, undo, read-only behavior, loading and clearing. The grow feature covers dragging in an unlimited area.

`ta-caret-blink` sets `accessibility.reduce_motion` to `off` in its own home on Windows: Windows Server reports reduced motion, which keeps the caret solid.

## Hand checks

- Use Vietnamese Telex or a CJK input method to check candidate placement, composition and commit. The headless `ta-ime` case reports this as blocked.
- Check the smoothness of scrolling and drag selection, including the handoff to the card at the scroll limit.
- With Orca or Narrator, check the field name, value and spoken selection as the caret moves. Check the single-line Name field in the form controls tour separately.
