# keyboard-navigation runner coverage

YARD `c228c4fe5236872093029b5725b2b757853c1fbb`.

On Linux and Windows, kbnav-palette-and-settings retains the palette Tab/Shift+Tab query-focus check. Opening Settings now requires a page pane and focused search, then Tab must visit at least three distinct controls. The separate kbnav-modal case still tests actual tour modals; it is not a Settings modal. The new settings-page feature checks Escape retention and previous-input focus restoration after Ctrl+W.

A person still judges focus-ring appearance throughout Settings, complete traversal of structured list/map actions, narrow layouts, and spoken navigation in VoiceOver, Narrator and Orca.

S47 runner update, YARD `d4d8c6b0e7fbe72662d483c16ee99876b6436841`:

- The root no longer has a page tab; page tours started with a variable have the left side bar closed with `Toggle Left Side Bar` in the title bar and the `Tours` icon in the Activity Bar.
- `F6` enters the Title Bar on `Toggle Left Side Bar`, then `Tab` visits `Keyboard navigation` (active page tab), `Tours` (Activity Bar icon), the tour's `Cases` tab, and the card controls in drawing order (and `Shift+Tab` walks the exact reverse). `kbnav-controls`, `kbnav-dropdown`, `kbnav-modal`, and `kbnav-composites` assert this order on initial entry and forward/backward wrapping.
- Every case closes its YARD window cleanly before finishing. Native desktop reruns remain required to confirm runner behavior on Linux and Windows.
