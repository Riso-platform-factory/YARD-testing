# rich-text runner coverage

YARD `0c8648de7b511b112b71e427f574ff6cf6990428`; `RICH_TEXT_TOUR`; target `rich_text_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `rich-text-spans-smoke` (`spans`): [{"screen": "Inline styles"}]
- `rich-text-links-smoke` (`links`): native ordered Group/Label/Link tree, in addition to startup; no link activation is certified.
- `rich-text-truncate-smoke` (`truncate`): [{"screen": "One line"}, {"screen": "Two lines"}]
- `rich-text-selectable-smoke` (`selectable`): [{"focus": "Selectable sample"}, {"key": "ctrl+a"}, {"key": "ctrl+c"}, {"trace": {"group": "rich-text-copy", "fields": {}}}, {"key": "Escape"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `rich-text-spans-smoke` (`spans`): [{"screen": "Inline styles"}]
- `rich-text-links-smoke` (`links`): native ordered Group/Label/Link tree, in addition to startup; no link activation is certified.
- `rich-text-truncate-smoke` (`truncate`): [{"screen": "One line"}, {"screen": "Two lines"}]
- `rich-text-selectable-smoke` (`selectable`): [{"focus": "Selectable sample"}, {"key": "ctrl+a"}, {"key": "ctrl+c"}, {"trace": {"group": "rich-text-copy", "fields": {}}}, {"key": "Escape"}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `spans` | Look at the card in One Dark and One Light, and with a larger UI font. | Bold, italic, bold italic, and struck-through words; code in the code font (Lilex) on a quiet chip; a word in a semantic color; Vietnamese, CJK, and emoji drawn in line. Everything follows the theme. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `links` | Click the `https://` link and the `mailto:` link. Then click the refused ones. `tab` to a link and press `enter`. Hover a link. | The allowed links are handed to the system, which opens them in the browser and the mail app; the group's status line says the link was handed off (it cannot confirm that an app opened: with no browser or mail app registered, nothing opens though the status says handed off). `javascript:`, `file:`, and a URL with a password do not open; the status line shows the refusal, and the trace has an `info` refusal inside `external-open`. `tab` shows a focus ring on each link in turn. Hovering shows the hand cursor and a tooltip with the URL. `rich-text-link-open{via}` at `debug`; YARD logs no URL. On Windows, when the system fails to open a link, GPUI itself logs the URL (known: YARD#31). | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `truncate` | Narrow and widen the window. | The one-line text ends with an ellipsis; the two- and three-line texts wrap and end their last line with an ellipsis, also when the cut falls inside a link or inside code. The ellipsis keeps the plain text style. A link cut away cannot be clicked or reached with `tab`. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `selectable` | Drag across the paragraphs, double-click a word, triple-click a line, `shift`-click; press `cmd-a` (`ctrl-a`) and `cmd-c` (`ctrl-c`); right-click inside the selection and on a link; press `shift-f10`; press `escape`. | The selection follows styles and wrapped lines. Copy puts the plain text on the clipboard, and the group's status line shows what was copied. The menu offers Copy, Copy Link (on a link: its URL), and Select All; focus returns to the text after it closes. `escape` clears the selection. `rich-text-copy{kind, via}` at `debug`; no copied text in any log line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| Accessibility (with `links` and `selectable`) | Run `RICH_TEXT_TOUR=links`, then `selectable`, and read the tree with VoiceOver (macOS), Accessibility Insights (Windows), or Accerciser (Linux). | Static text with links is a group of text and links (with their URLs); the selectable text is a read-only document whose text and selection a screen reader can read, with its links. The pinned adapters do not pass every property (see `docs/src/development/text-area.md`). | Hand: roles, properties and announcements remain |

The links smoke case saves linked-tree.json on both adapters and the report
rechecks it. Both sample groups must be unnamed, with no text/value on the
group. Direct Label and Link children must contain exactly the sample's
visible strings in source order, with no missing or duplicated runs.
Unlinked rich text keeps its existing caption/span/truncation smoke checks.
The shared tour-caption helpers still accept native text or observed pixels;
they do not assume that a linked rich text has its full sentence as a name.
