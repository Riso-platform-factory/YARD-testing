# spellcheck runner coverage

YARD `afcf4bcdabd3784dcce8d6cd2a1e8e122edde350`; `SPELLCHECK_TOUR`; target `spellcheck_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `spellcheck-fields-smoke-linux` (`fields`): [{"screen": "unavailable"}]
- `spellcheck-menu-smoke` (`menu`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `spellcheck-fields-smoke` (`fields`): startup observation only; no interaction is certified.
- `spellcheck-menu-smoke` (`menu`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `fields` | Look at the text area (English and Vietnamese sentences with a few misspelled words), the English field, the Vietnamese field, and the password field. Scroll the text area. Type a new misspelled word and pause. Turn **Spelling** off, then on. | Wavy underlines in the theme's warning colour under exactly the misspelled words, only where text is visible, appearing about a quarter of a second after typing stops. The Vietnamese field underlines Vietnamese misspellings when a Vietnamese dictionary is installed, and otherwise shows "unavailable" (it never checks Vietnamese as English). The password field is never underlined. Turning spelling off removes every underline. Each field's status line shows its language or why it is unavailable. On Linux, every field shows "unavailable". `spellcheck-discover` and `spellcheck-check{backend}` with counts only; no text or word in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `menu` | Right-click a misspelled word, choose a suggestion, then undo. Right-click another and choose **Ignore**. Right-click a third and choose **Learn in this app**, then restart the tour with the same `YARD_HOME`. Put the caret in a misspelled word and open the menu from the keyboard (`shift-f10`, or the menu key). | The menu starts with up to five suggestions, then **Ignore** and **Learn in this app**, then the usual items; a loading row first if suggestions are slow. A suggestion replaces only that word, and one undo brings it back. Ignore removes that word's underline in that field only. A learned word is no longer underlined, also after the restart, and is in `YARD_HOME`'s word list, not the system's. The keyboard menu matches the pointer's. `spellcheck-suggest` and `spellcheck-word{action}`; no word or suggestion in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
