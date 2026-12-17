# keyboard-navigation runner coverage

YARD `26e3fd0b611dc1e286bee718358dac674587b31d`.

On Linux and Windows, kbnav-palette-and-settings retains the palette Tab/Shift+Tab query-focus check. Opening Settings now requires a page pane and focused search, then Tab must visit at least three distinct controls. The separate kbnav-modal case still tests actual tour modals; it is not a Settings modal. The new settings-page feature checks Escape retention and previous-input focus restoration after Ctrl+W.

A person still judges focus-ring appearance throughout Settings, complete traversal of structured list/map actions, narrow layouts, and spoken navigation in VoiceOver, Narrator and Orca.

S43 adds the root page tab before the body. Controls and composites now assert that stop on initial entry and forward/backward wrapping; modal launch and dropdown entry account for it too.
