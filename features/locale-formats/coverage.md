# locale-formats runner coverage

YARD `c228c4fe5236872093029b5725b2b757853c1fbb`.

Both systems retain the number-format smoke and now drive the Settings page language dropdown (matched by combobox role as well as name, to avoid its enclosing Locale group): Ctrl+comma, search for language.locale, select Tiếng Việt, English, then Follow system, and Escape back to Locale formats. Each write/reset and page open/close requires a completed lifecycle group after the triggering action; screenshots and privacy checks remain real tour observations.

A person still checks every formatter style and length, exact date/time/relative/list output, pointer and keyboard choice parity, the full language-menu order, saved-file removal for Follow system, and native speech. Locale smoke does not claim those unobserved details.

## Earlier coverage and runner findings

# locale-formats runner coverage

YARD `c228c4fe5236872093029b5725b2b757853c1fbb`; `LOCALE_FORMATS_TOUR`; target `locale_formats_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `locale-formats-formats-smoke` (`formats`): [{"click": "English"}, {"screen": "1,234,567"}, {"trace": {"group": "locale-formatter-init", "fields": {}}}]
- `locale-formats-settings-smoke` (`settings`): Settings page language dropdown and Escape sequence; see the current coverage above.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `locale-formats-formats-smoke` (`formats`): [{"click": "English"}, {"screen": "1,234,567"}, {"trace": {"group": "locale-formatter-init", "fields": {}}}]
- `locale-formats-settings-smoke` (`settings`): Settings page language dropdown and Escape sequence; see the current coverage above.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `formats` | Look at the card, then press "English" and "Tiếng Việt" a few times. | `1234567` and `1234567.50` with the language's grouping and decimal separator (`1,234,567.50` and `1.234.567,50`); a fixed date (29 February 2028) in short, medium, and long; a time in short and medium (12-hour in English, 24-hour in Vietnamese); date and time in three lengths; three relative times (3 minutes ago, in 2 hours, now); the list A, B, C ("A, B, and C" and "A, B và C"). Everything redraws in place. `locale-formatter-init` once per kind and length after each change; no value, date, or list item in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `settings` | Open Settings → Language. Choose Tiếng Việt, then English, then Follow system, with the mouse and with the keyboard. | The dropdown lists Follow system first, then English and Tiếng Việt by their own names; the interface changes language at once; Follow system removes the setting from `settings.json`. `settings-editor-change{section, field}`; the configured tag in no line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |

## Run 1 harness corrections

The run 1 failure audit is recorded outside this public repository. These are the final configured observations; expected content and diagnostic failures remain required.

- `locale-formats-formats-smoke`: [{"click": "Tiếng Việt"}, {"trace": {"group": "locale-formatter-init", "completed": true, "group_fields": {"kind": "number", "style": "decimal"}}}, {"click": "English"}, {"trace": {"group": "locale-formatter-init", "completed": true, "group_fields": {"kind": "number", "style": "decimal"}}}, {"screen": "1,234,567"}]


S44 settings smoke verifies Settings › General before searching for language.locale; the Locale control remains on General and cross-page search still finds it.
