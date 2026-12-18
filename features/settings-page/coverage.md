# settings-page runner coverage

YARD `c228c4fe5236872093029b5725b2b757853c1fbb`.

The three cases run on both Linux and Windows using the real accessibility tour. Each checks a11y-tour-init, the previous Accessibility card, settings-editor-open and page-open, a native Settings pane, and a focused Search settings input. Every case captures screenshots, scans operation privacy, and uses the frame's diagnostic ERROR checks. Completed-process reporting additionally scans lifecycle, rotated diagnostic logs, stdout and stderr for the synthetic no-match query.

- settings-page-open opens with Ctrl+comma and verifies native search focus.
- settings-page-search types language.locale, checks its native input value, matching Locale and absence of Proxy, captures the filtered page, then types a unique nonsense query and requires No settings match with no matching settings fields.
- settings-page-escape focuses the previous Name input first, opens Settings, sends Escape and verifies Settings remains open, then sends Ctrl+W and checks page-close, absence of search and restored native Name focus, and captures the returned Accessibility card.

A person still checks Cmd+comma on macOS, menu and palette entry points, repeated opening without duplicate pages, the tab close button, accent-insensitive English/Vietnamese search, responsive layouts, list/map and nested editing, value sources, Follow system, repair, extension descriptions, Settings field help/invalid state/live announcements and real screen-reader speech. No runtime pass is claimed before the runner executes these cases.

Run 49957887490 triage: each case still requires the focused search to be empty, with the full native label and placeholder metadata. Visible placeholder evidence comes from a crop of the native field bounds (AT-SPI on Linux, UIA on Windows), saved as page-search.png with its OCR transcript. Single-line OCR accepts one missing or substituted first glyph because the caret can overlap it; every remaining character of Search settings must still be recognized from pixels. Blank crops, metadata alone, wrong suffixes and extra surrounding words fail. The full page screenshot remains page.png. Other captions retain exact OCR expectations.

R8 after run 49965014033: focused-placeholder OCR preserves the raw native crop, adds 16 pixels of the dominant field-edge background on every side, then enlarges it 2x into page-search-ocr.png before single-line recognition. Its separate transcript is retained; empty recognition still fails. The shared Linux Settings reader treats absent attributes on ordinary nodes as an empty map, waits at most 10 seconds for the required page/search evidence, and prints a traceback immediately for unexpected errors. The same reader serves managed-config-locked and managed-config-updates. Native crop lookup waits for usable field bounds and gives a named bounded failure instead of dereferencing absent bounds.


S44 open checks require the localized General breadcrumb; filtered Locale evidence requires General › Language, reflecting search grouping and the new default page. Search focus and empty-state behavior remain required.


S45: Settings breadcrumb checks read unnamed Linux labels through the AT-SPI Text interface; native adapter snapshots already preserve this value.


Run 50265084100 follow-up: Runtime and report text reads explicitly use UTF-8 (including BOM handling) on Windows. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.


Round 3: AT-SPI snapshots now record a separate `text` field using `Atspi.Text.get_character_count` and `Atspi.Text.get_text` with the explicit end offset. Static label checks consume `text`, independently of an empty Name or Value. Editable fields retain their value checks. Empty Text content still fails and the snapshot is saved; no text is reconstructed from the catalog or screenshot. The 22 round-two label defect entries are withdrawn because their dumps do not establish empty Text content. Native reruns are required to judge the new observations.
