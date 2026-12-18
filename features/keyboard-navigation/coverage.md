# keyboard-navigation runner coverage

YARD `c228c4fe5236872093029b5725b2b757853c1fbb`.

On Linux and Windows, kbnav-palette-and-settings retains the palette Tab/Shift+Tab query-focus check. Opening Settings now requires a page pane and focused search, then Tab must visit at least three distinct controls. The separate kbnav-modal case still tests actual tour modals; it is not a Settings modal. The new settings-page feature checks Escape retention and previous-input focus restoration after Ctrl+W.

A person still judges focus-ring appearance throughout Settings, complete traversal of structured list/map actions, narrow layouts, and spoken navigation in VoiceOver, Narrator and Orca.

S43 adds the root page tab before the body. Controls and composites now assert that stop on initial entry and forward/backward wrapping; modal launch and dropdown entry account for it too.


S44 audit: the shared settings-page open check now verifies General. This feature walks distinct controls rather than old section positions, so its six-Tab traversal requires no position rewrite. The new settings-groups keyboard case verifies the stronger page traversal and Tab boundary contract.


S45 runner update, YARD `076ece5cc884c7faddd1fdf4167ace4678951386`:

- The selected tour is Keyboard navigation, with a focusable Cases tab between Pages and card controls.


Run 50265084100 follow-up: Removed the assumed extra Cases Tab stop; selecting a tour page already establishes body focus. F6 enters Pages for initial traversal. Normal forward and backward wrapping checks remain. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.
