# settings-groups (S44)

Pinned YARD `23ba025e7ea9277a26d6d1458d66849d9803bee7`.

Both Linux and Windows run seven cases using real keys and pointer clicks inside the YARD window. AT-SPI/UIA only observe the tree. Each case uses an isolated home, restores the English fixture and default theme, and closes the Settings tab and every YARD window. No external system settings change.

| Case | Evidence |
| --- | --- |
| settings-groups-pages | The search field on the page, beside the list of sections and not inside it, Preferences then System, six pages in order (General, Appearance, Accessibility, Shortcuts in Preferences; Network, Extensions in System), exact names, group membership and selected state; General and Appearance breadcrumbs, headline, descriptions, Theme and Font and spacing groups; screenshots. |
| settings-groups-search | The query `system` matches Appearance and Accessibility; page/subgroup headings, Network label dimming measured against its unfiltered screenshot, nonsense query and no-match message, clear restores selected Appearance; screenshots. |
| settings-groups-advanced | Initially collapsed native expanded state; keyboard Tab/Enter expands, pointer click collapses; screenshots and native expanded state in both adapters. |
| settings-groups-keyboard-a11y | Down and Up traverse all six pages, selection follows focus, group headings skipped, Enter selection, Tab enters a page control; exact English and Vietnamese names, breadcrumb and descriptions. |
| settings-groups-trace | Appearance and Network `settings-page-select` groups with only `page`; all finished JSONL, diagnostic rotations, stdout and stderr scanned for query/value sentinels, all line fields checked for value/search text keys, and `settings-*` / `settings_editor` trace events checked for `system`. |
| settings-groups-shortcuts | Open Shortcuts and filter by `focus`. Verify Focus Down and Focus Left keys within their list rows and capture the page. Narrow to `focusdown`, click Change, wait for capture, type Ctrl+J then Ctrl+G and press Enter. Check the new row label, Restore button, Shell binding and default unbind for `yard::FocusDown` in `home/config/keymap.json`. Restore must clear both entries and bring back the default keys. Keep before-restore and after-restore keymap snapshots. |
| settings-groups-shortcuts-vi | Repeat the full edit and restore in an isolated Vietnamese home using Phím tắt, Thay đổi, the Vietnamese capture prompt and Khôi phục. The action title uses the editor’s fallback `yard: focus down` in both languages. |

The shortcut cases exclude conflict handling, Remove, cancellation, malformed keymaps, persistence across restarts and dispatching the edited shortcut.

The lifecycle GroupStart schema has no level member at this pin. The pinned editor source uses `tracing::info_span!("settings-page-select", page = key)`; runtime evidence proves group identity and fields but cannot independently distinguish INFO from another span level. An explicit level is checked if a future recorder supplies it. Neither synthetic unit evidence nor source inspection claims a native Linux/Windows run.

The Advanced case strictly requires the native expanded state on Windows (`ExpandCollapsePattern`). On Linux, the pinned AccessKit AT-SPI adapter (`accesskit_atspi_common` 0.19.1) never maps `Expandable`/`Expanded`; this is tracked as [YARD#85](https://github.com/Riso-platform-factory/YARD/issues/85). Linux `settings-groups-advanced` checks keyboard Tab reach, verifies the focused Advanced button lies within window bounds per `docs/src/development/settings-groups.md:70`, verifies `Color customizations` appears on Enter and disappears on pointer click, records the missing AT-SPI states in `settings-groups-advanced-result.json` and `checks.txt`, and ends `BLOCKED` (not `FAIL`) when all other checks pass. Both Linux and Windows fail before clicking with `"Focused Advanced button not scrolled into view (settings-groups.md:70)"` if the focused Advanced button lies outside the visible area (window bounds, and on Windows also the screen work area clear of the taskbar) after Tab; Windows `Start-Yard` fits the YARD window into the screen work area before driving it, and pointer clicks fail naming `"under the taskbar"` if a target centre lies outside the work area. In `settings-groups-keyboard-a11y`, the Vietnamese phase expects the `Appearance` (`Giao diện`) page left selected by the English phase before clicking `General` (`Chung`) and walking all six Vietnamese pages.

Screenshots retain the visual evidence for cards, row alignment and borders. The runner checks named subgroup containers; it does not claim a native property for a painted frame, icon shape or divider. Network dimming is measured on a dark palette with text-only crops and no selected-row fill. Other visual sizes, compact mode, app-specific pages, repair, and automatic Advanced expansion are outside these cases.


S45 runner update, YARD `23ba025e7ea9277a26d6d1458d66849d9803bee7`:

- Linux unnamed breadcrumb labels expose text through Text.
- PowerShell native argument quoting can strip JSON quotes; base64 preserves the dark palette fixture.


Run 50265084100 follow-up: The subshell cleanup now terminates and waits for its own process on failure, preventing the dark Settings window from leaking into subsequent cases. The earlier dumps did not have a separate Text-interface field; the round-two label-defect classification is withdrawn. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.


Round 3: AT-SPI snapshots now record a separate `text` field using `Atspi.Text.get_character_count` and `Atspi.Text.get_text` with the explicit end offset. Static label checks consume `text`, independently of an empty Name or Value. Editable fields retain their value checks. Empty Text content still fails and the snapshot is saved; no text is reconstructed from the catalog or screenshot. The 22 round-two label defect entries are withdrawn because their dumps do not establish empty Text content. Native reruns are required to judge the new observations.
