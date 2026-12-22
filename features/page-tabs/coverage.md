# page-tabs (S43)

Pinned YARD: `02b0d9430cff9acab245314a063e5435951af9a9`.

Linux and Windows run the same four cases using real window keys and native AT-SPI/UIA trees.

| Case | Evidence |
| --- | --- |
| page-tabs-root | Only open pages have tabs (no root tab); closing the last page removes Pages, restores plain window title `yard` in Title Bar and root hint, and refuses another ClosePage with INFO. |
| page-tabs-settings | Settings tab and body, Escape retention, next/previous wrapping across pages only, Ctrl+W close, restored Name focus. |
| page-tabs-a11y | English and Vietnamese list/tab/close names and selected state; language restored to English in the isolated home. |
| page-tabs-trace | DEBUG `root shown` on closing the last page, INFO root close refusal; page-select page/via key, open, close; no page-action ERROR or Settings title in completed application streams. |

The root title yard is also the product and Rust module name: privacy checks reject it as a structured line value or entire message, rather than rejecting product/module metadata. Session order, overflow scrolling, pointer close/middle click, modal blocking, F6 arrows, and custom title-bar colors are outside these four cases. The window-bars feature checks status claims and joined colors; keyboard-navigation accounts for the side bar toggle, active page tab, and Tours Activity Bar icon before body controls.

Local verification judges synthetic native evidence and malformed trace evidence. Native Linux/Windows runs require their CI desktops and are not claimed by local unit checks.


Triage 2: language switching writes the isolated profile and waits for translated native names; locale logs intentionally carry source/status, not the resolved language. Global diagnostics use the shared harness policy for known close defects and environment errors. Page-action errors remain forbidden; title privacy excludes the exact product startup metadata and the portal Settings proxy task name.


S44 opening a Settings tab requires its General breadcrumb in en/vi in addition to tab and search focus evidence.


S45 runner update, YARD `eaea8858f23f86751303f54a3ab6ca3eeca516e2`:

- Linux breadcrumb text is exposed by the Text interface, with an empty accessible name.
- Capture AT-SPI Text evidence for breadcrumb labels.
- A11Y_TOUR now opens an Accessibility page beside Tours.
- S45 adds a permanent Tours root before variable-opened pages.
- Root refusal is tested after closing the tour page.
- Settings is now the third page.
- Cycle between adjacent Accessibility and Settings pages; close the tour before asserting root refusal.
- Model the S45 Tours root and variable-opened tour.
- Settings ancestry reflects preceding tour tab.


Run 50265084100 follow-up: The permanent root tab label is yard, not Tours. Settings still requires its native General breadcrumb; the earlier blank-label finding is withdrawn pending an explicit Text-interface dump. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.


Round 3: AT-SPI snapshots now record a separate `text` field using `Atspi.Text.get_character_count` and `Atspi.Text.get_text` with the explicit end offset. Static label checks consume `text`, independently of an empty Name or Value. Editable fields retain their value checks. Empty Text content still fails and the snapshot is saved; no text is reconstructed from the catalog or screenshot. The 22 round-two label defect entries are withdrawn because their dumps do not establish empty Text content. Native reruns are required to judge the new observations.


S47 runner update, YARD `eaea8858f23f86751303f54a3ab6ca3eeca516e2`:

- The root has no tab; only open pages appear in `Pages`, each with its close button, and window title plain text `yard` is hidden while a page is open.
- `page-tabs-root` closes the initial `Accessibility` tab and checks the no-page state: no `Pages` tab list, plain title text `yard` in Title Bar, root hint visible, and `ClosePage` refused at `INFO`.
- `page-tabs-trace` also checks the `DEBUG` `"root shown"` line in `page-close` when the last page closes.
