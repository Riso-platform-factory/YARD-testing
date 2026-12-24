# vscode-themes runner coverage

YARD `c228c4fe5236872093029b5725b2b757853c1fbb`.

On Linux and Windows, themes-settings-dropdowns opens the Settings page, requires its pane and focused search, selects Theme, and checks the existing complete Dark and Light choice lists. Escape closes each dropdown while the Settings page remains open. Theme import, rendering, reload, missing-theme and privacy cases retain their checks.

A person still checks subjective theme appearance, contrast, high-contrast system integration, installed editor interoperability and spoken dropdown choices.


S44 theme dropdown checks open Appearance instead of the removed Theme sidebar section on both systems.


S45 runner update, YARD `6b0cb929484eebf5a7e084d06c49d5ddb334711e`:

- The FormRow swatch is in the value column rather than the old left aligned card; sample its interior.
- FormRow right-aligns a 32 by 24 swatch; locate its geometry across the card instead of sampling a fixed left column.
- S45 permits inert resource registration without opening a tab; init trace must still be absent.


Run 50265084100 follow-up: Swatch detection tracks its center across rounded and bordered rows, rather than requiring identical pixel-run width and color from row to row. Saved Linux and Windows Dark Modern screenshots pass. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.
# Round 22 derived theme and appearance

A light Zed family fixture names border, translucent panel_background and
element_hover, omits the derived pane and overlay keys, and contains one
invalid accent among valid ones. Both runners require theme application,
the visible "Registered themes" heading and a window crop, one invalid-accent WARN without any
colour value, and no appearance-change on an unchanged startup. Derived
colours are not directly exposed by the current tour's swatch snapshot.
The window background must match the fixture's explicit background. Only
the derived-key pixel sub-check is BLOCKED in derived-pixel-subcheck.json:
no surface is identified with the pane or overlay keys, and a visible
border could be using the explicitly named border instead. The case still
requires its heading, background pixels, theme-apply trace and private WARN.

The plain-shell text pixel check is BLOCKED: the reachable theme root card
uses UI-kit Label, Headline and StatusLine rather than a raw GPUI text label.
Those explicitly styled labels cannot isolate inherited shell text colour.
A reachable raw text fixture is needed before asserting its pixels.
