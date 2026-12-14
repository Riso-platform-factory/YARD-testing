# date-pickers runner coverage

YARD `8da568e28b63f468e61acf3e82ec14428489ff8f`; `DATE_PICKERS_TOUR`; target `date_pickers_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `date-pickers-date-smoke` (`date`): [{"click": "Bounded date"}, {"trace": {"group": "picker-open", "fields": {}}}, {"key": "Escape"}]
- `date-pickers-time-smoke` (`time`): [{"screen": "Time bounds"}, {"screen": "Appointment time"}]
- `date-pickers-range-smoke` (`range`): [{"click": "Report range"}, {"trace": {"group": "picker-open", "fields": {}}}, {"key": "Escape"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `date-pickers-date-smoke` (`date`): [{"click": "Bounded date"}, {"trace": {"group": "picker-open", "fields": {}}}, {"key": "Escape"}]
- `date-pickers-time-smoke` (`time`): [{"screen": "Time bounds"}, {"screen": "Appointment time"}]
- `date-pickers-range-smoke` (`range`): [{"click": "Report range"}, {"trace": {"group": "picker-open", "fields": {}}}, {"key": "Escape"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `date` | Open the first picker (bounded to 1–28 February 2028) and move with the arrow keys, `home`, `end`, `pageup`, `pagedown`; try a day past the bounds; choose one. Open the second (no weekends) and try a Saturday. Press Tiếng Việt and open again. | The calendar opens on the value; keys move as the contract says; days out of bounds and weekends explain themselves and cannot be chosen; the month buttons stop at the bounds; the status line shows the chosen date. In Vietnamese the week starts on Monday and the names change. `picker-open`, `picker-commit`, `picker-refuse` with fixed kinds; no date in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `time` | Step the hour and minute with `up` and `down`, type digits, step past 23:59 or the bounds, switch AM and PM. Press Tiếng Việt. | English shows a 12-hour clock with AM/PM; Vietnamese a 24-hour clock. Steps past an end are refused with a message, never wrapped. `picker-commit{kind=time}`; no time in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `range` | Choose a start, then an end across the disabled day (refused), then a valid end; press Apply. Start another and press `escape`. | The span is previewed while moving, the disabled day explains the refusal, Apply is enabled only for a valid range and commits once; `escape` discards the draft. The status line shows the applied range. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
