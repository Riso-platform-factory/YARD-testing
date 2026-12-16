# spellcheck runner coverage

YARD `9f266e499523e414590b05ac2821b79e0b857f74`; `SPELLCHECK_TOUR`; target `spellcheck_tour`.

On Linux, the workflow installs `hunspell-en-us` and `hunspell-vi` when `spellcheck` is selected so YARD exercises its real Spellbook Hunspell reader. Every case verifies the rendered title by OCR, its `spellcheck-tour-init` lifecycle group, trace privacy (no words, text, suggestions, or dictionary paths), zero spellcheck `WARN`/`ERROR` lines, and the frame's shared diagnostic log check.

## linux

- `spellcheck-fields-linux` (`fields`, with `hunspell-en-us` and `hunspell-vi` installed):
  - Verifies via AT-SPI `status bar` nodes (YARD#39) that **Mixed text** and **English** resolve to English (`en-US`), **Vietnamese** resolves to Vietnamese (`vi-VN`), and **Password** reports `Off`.
  - Captures 1x crops of the **English**, **Vietnamese**, and **Password** inputs, toggles the **Spelling** switch off, verifies all status lines switch to `Off`, re-crops, and asserts warning-coloured underline pixels are drawn in the lower band of **English** and **Vietnamese** when spelling is on and disappear when off, while **Password** has no underline.
  - Verifies `spellcheck-discover{backend=linux}` (`count >= 2`), **exactly 2** `spellcheck-load{backend=linux}` groups (`result=available` with `elapsed_us`, proving one load per language used even with two English fields), and `spellcheck-check{backend=linux}` (`count >= 1` for each checked field), with no `WARN`/`ERROR` and no leaked words, text, or dictionary paths.
- `spellcheck-fields-no-dictionaries-linux` (`fields`, with `DICPATH` unset and `XDG_DATA_HOME` / `XDG_DATA_DIRS` pointing to empty temporary folders):
  - Verifies via AT-SPI `status bar` nodes that **Mixed text**, **English**, and **Vietnamese** show `Unavailable (dictionary missing)` and **Password** shows `Off`.
  - Verifies `spellcheck-discover{backend=linux}` logs `count=0` (`DEBUG`) and `spellcheck unavailable` (`INFO`, `reason=NoLanguage`), with **zero** `spellcheck-load`, **zero** `spellcheck-check`, no `WARN`/`ERROR`, and no leaked words or temporary folder paths.
- `spellcheck-menu-smoke` (`menu`, with `hunspell-en-us` installed):
  - Verifies the status line resolves to English (`en-US`), focuses the **Spelling menu** input (`entry`/`text`), places the caret inside `"Chek"` (`Home`, `Right`), and opens the context menu from the keyboard (`Shift+F10`).
  - Reads the loaded AT-SPI `menu` items and verifies 1–5 enabled suggestions appear first (not loading/no-suggestions placeholders), immediately followed by **Ignore** and **Learn in this app**, then the standard text actions (**Undo**, **Redo**, **Cut**, **Copy**, **Paste**, **Select All**).
  - Verifies `spellcheck-discover{backend=linux}`, **exactly 1** `spellcheck-load{backend=linux}`, `spellcheck-check{backend=linux}`, and `spellcheck-suggest{backend=linux}` with a count matching the AT-SPI menu suggestions, zero `WARN`/`ERROR`, and no leaked words, suggestions, or dictionary paths.

Remaining hand checks on Linux:
- Scrolling the **Mixed text** area, typing a new misspelled word, and verifying the 250 ms debounce, visible-only clipping, and wavy underline visual appearance.
- Opening the context menu by pointer right-click on a misspelled word, observing the loading row if suggestions are slow, choosing a suggestion to replace one word and undoing in one step, **Ignore** scoped to one field, **Learn in this app** persisting in `YARD_HOME`'s word list across restart without modifying system dictionaries, and `spellcheck-word{action}` trace inspection.
- Screen-reader announcements (note YARD#25: Linux text inputs do not yet expose an AT-SPI text interface).

## windows

- `spellcheck-fields-smoke` (`fields`): startup observation only; no interaction is certified.
- `spellcheck-menu-smoke` (`menu`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---|---|
| `fields` | Look at the text area (English and Vietnamese sentences with a few misspelled words), the English field, the Vietnamese field, and the password field. Scroll the text area. Type a new misspelled word and pause. Turn **Spelling** off, then on. | Wavy underlines in the theme's warning colour under exactly the misspelled words, only where text is visible, appearing about a quarter of a second after typing stops. The Vietnamese field underlines Vietnamese misspellings when a Vietnamese dictionary is installed, and otherwise shows "unavailable" (it never checks Vietnamese as English). The password field is never underlined. Turning spelling off removes every underline. Each field's status line shows its language or why it is unavailable. On Linux, YARD reads the installed Hunspell dictionaries (install `hunspell-en-us` and `hunspell-vi` on Debian or Ubuntu): the same underlines; without a dictionary, each field shows `Unavailable (dictionary missing)` (YARD's `NoLanguage`). `spellcheck-discover`, `spellcheck-load{backend=linux}` once per language on Linux, and `spellcheck-check{backend}` with counts only; no text, word, or dictionary path in any line. | Linux: covers available en/vi status lines, warning-coloured underlines on/off vs Password, empty-dictionary `Unavailable (dictionary missing)` status + `NoLanguage` `INFO` + zero `spellcheck-load`, `discover`/`load`-once/`check` trace, and privacy; scrolling, typing/debounce, wavy visual look, and screen-reader announcements stay hand checks. Windows: startup smoke only. |
| `menu` | Right-click a misspelled word, choose a suggestion, then undo. Right-click another and choose **Ignore**. Right-click a third and choose **Learn in this app**, then restart the tour with the same `YARD_HOME`. Put the caret in a misspelled word and open the menu from the keyboard (`shift-f10`, or the menu key). | The menu starts with up to five suggestions, then **Ignore** and **Learn in this app**, then the usual items; a loading row first if suggestions are slow. A suggestion replaces only that word, and one undo brings it back. Ignore removes that word's underline in that field only. A learned word is no longer underlined, also after the restart, and is in `YARD_HOME`'s word list, not the system's. The keyboard menu matches the pointer's. `spellcheck-suggest` and `spellcheck-word{action}`; no word or suggestion in any line. | Linux: covers keyboard context menu (`Shift+F10`) on `"Chek"`, AT-SPI ordering (1–5 suggestions, **Ignore**, **Learn in this app**, standard text actions), `discover`/`load`-once/`check`/`suggest` trace, and privacy; pointer right-click, choosing a suggestion + undo, Ignore, Learn + restart persistence, and `spellcheck-word` stay hand checks. Windows: startup smoke only. |
