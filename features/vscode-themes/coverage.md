# vscode-themes runner coverage

YARD `c228c4fe5236872093029b5725b2b757853c1fbb`.

On Linux and Windows, themes-settings-dropdowns opens the Settings page, requires its pane and focused search, selects Theme, and checks the existing complete Dark and Light choice lists. Escape closes each dropdown while the Settings page remains open. Theme import, rendering, reload, missing-theme and privacy cases retain their checks.

A person still checks subjective theme appearance, contrast, high-contrast system integration, installed editor interoperability and spoken dropdown choices.


S44 theme dropdown checks open Appearance instead of the removed Theme sidebar section on both systems.


S45 runner update, YARD `c8a88574fa2a0307d36d3410379ead182876ea97`:

- The FormRow swatch is in the value column rather than the old left aligned card; sample its interior.
- FormRow right-aligns a 32 by 24 swatch; locate its geometry across the card instead of sampling a fixed left column.
- S45 permits inert resource registration without opening a tab; init trace must still be absent.


Run 50265084100 follow-up: Swatch detection tracks its center across rounded and bordered rows, rather than requiring identical pixel-run width and color from row to row. Saved Linux and Windows Dark Modern screenshots pass. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.
