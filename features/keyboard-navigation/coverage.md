# keyboard-navigation runner coverage

YARD `579536069424b23bd8f7feea2d7289ea102ca09d`.

On Linux and Windows, kbnav-palette-and-settings retains the palette Tab/Shift+Tab query-focus check. Opening Settings now requires a page pane and focused search, then Tab must visit at least three distinct controls. The separate kbnav-modal case still tests actual tour modals; it is not a Settings modal. The new settings-page feature checks Escape and previous-input focus restoration.

A person still judges focus-ring appearance throughout Settings, complete traversal of structured list/map actions, narrow layouts, and spoken navigation in VoiceOver, Narrator and Orca.
