# settings-page runner coverage

YARD `97a8ae7fcf583f1bf495ca2fad5f5b52c74633e5`.

The three cases run on both Linux and Windows using the real accessibility tour plus the existing Settings editor tour registration. Each checks a11y-tour-init and settings-editor-tour, the previous Accessibility card, settings-editor-open and page-open, a native Settings pane, and a focused Search settings input. Every case captures screenshots, scans operation privacy, and uses the frame's diagnostic ERROR checks. Completed-process reporting additionally scans lifecycle, rotated diagnostic logs, stdout and stderr for the synthetic no-match query.

- settings-page-open opens with Ctrl+comma and verifies native search focus.
- settings-page-search types page_size, checks its native input value, matching Page size and absence of Greeting, captures the filtered page, then types a unique nonsense query and requires No settings match with no tour fields.
- settings-page-escape focuses the previous Name input first, opens Settings, sends Escape, checks page-close, absence of search and restored native Name focus, and captures the returned Accessibility card.

A person still checks Cmd+comma on macOS, menu and palette entry points, repeated opening without duplicate pages, the close button, accent-insensitive English/Vietnamese search, responsive layouts, list/map and nested editing, value sources, Follow system, repair, extension descriptions, Settings field help/invalid state/live announcements and real screen-reader speech. No runtime pass is claimed before the runner executes these cases.
