# page-tabs (S43)

Pinned YARD: `02b0d9430cff9acab245314a063e5435951af9a9`.

Linux and Windows run the same four cases using real window keys and native AT-SPI/UIA trees.

| Case | Evidence |
| --- | --- |
| page-tabs-root | One selected root tab named yard in Pages; no root close button. |
| page-tabs-settings | Settings tab and body, Escape retention, next/previous wrapping, Ctrl+W close, restored Name focus. |
| page-tabs-a11y | English and Vietnamese list/tab/close names and selected state; language restored to English in the isolated home. |
| page-tabs-trace | INFO root close refusal; page-select page/via key, open, close; no page-action ERROR or Settings title in completed application streams. |

The root title yard is also the product and Rust module name: privacy checks reject it as a structured line value or entire message, rather than rejecting product/module metadata. Session order, overflow scrolling, pointer close/middle click, modal blocking, F6 arrows, and custom title-bar colors are outside these four cases. The window-bars feature checks status claims and joined colors; keyboard-navigation accounts for the root tab before body controls.

Local verification judges synthetic native evidence and malformed trace evidence. Native Linux/Windows runs require their CI desktops and are not claimed by local unit checks.


Triage 2: language switching writes the isolated profile and waits for translated native names; locale logs intentionally carry source/status, not the resolved language. Global diagnostics use the shared harness policy for known close defects and environment errors. Page-action errors remain forbidden; title privacy excludes the exact product startup metadata and the portal Settings proxy task name.


S44 opening a Settings tab requires its General breadcrumb in en/vi in addition to tab and search focus evidence.


S45 runner update, YARD `cec7282a5bbb11de1b51269c5345f73c52662350`:

- Linux breadcrumb text is exposed by the Text interface, with an empty accessible name.
- Capture AT-SPI Text evidence for breadcrumb labels.
- A11Y_TOUR now opens an Accessibility page beside Tours.
- S45 adds a permanent Tours root before variable-opened pages.
- Root refusal is tested after closing the tour page.
- Settings is now the third page.
- Cycle between adjacent Accessibility and Settings pages; close the tour before asserting root refusal.
- Model the S45 Tours root and variable-opened tour.
- Settings ancestry reflects preceding tour tab.
