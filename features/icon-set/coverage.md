# icon-set runner coverage

YARD `ddae38c6a8504d94c5546252b4ce7fd9cc8befc6`; `ICON_SET_TOUR`; target `icon_set_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `icon-set-compare-smoke` (`compare`): startup observation only; no interaction is certified.
- `icon-set-gallery-smoke` (`gallery`): [{"focus": "Search by icon ID"}, {"type": "zzz"}, {"trace": {"group": "icon-set-tour-filter", "fields": {"matches": 0}}}, {"screen": "No matching icons"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `icon-set-compare-smoke` (`compare`): startup observation only; no interaction is certified.
- `icon-set-gallery-smoke` (`gallery`): [{"focus": "Search by icon ID"}, {"type": "zzz"}, {"trace": {"group": "icon-set-tour-filter", "fields": {"matches": 0}}}, {"screen": "No matching icons"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `compare` | Look at each row, in the light and the dark theme. | Each row pairs a Zed icon with a Lucide icon (Plus beside Calendar, Check beside Search, Close beside Folder, Info beside Settings, Warning beside Database, Person beside Bell) at 12, 16, and 48 px and in the default, muted, accent, and warning colors. Lucide's strokes are as thin as Zed's and its shapes the same size; none looks heavier, larger, or blurred. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `gallery` | Type in the search field (for example `arrow`, `clock`, `zzz`), change the size and the color, scroll, and click an icon. | All 2,159 built-in icons in a grid that scrolls smoothly; the status line says how many match ("12 of 2,159"); clicking one shows its id (`yard.clock_4`) and `IconName` (`Clock4`). A search with no match says so. `icon-set-tour-filter` logs the number of matches, never the search text. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
