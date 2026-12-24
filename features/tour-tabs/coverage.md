# Tour tabs (S45)

Pinned YARD: `48c093677deb99581dc9036ce06b6eb1563c2d93`.

Both Linux and Windows register these six cases. Input uses real keys and pointer coordinates inside the observed application window. The runner closes the parent and own-window child and restores the isolated language setting to English.

| Case | Required evidence |
| --- | --- |
| tour-tabs-list | Plain dev Tours list, seven groups in contract order, every catalog row sorted by title within its group, visible description and applicable tag, native row name and description; case and accent folded search, hidden groups, no-match and cleared search; native snapshots and screenshots. |
| tour-tabs-open | Click Data table, Enter on a keyboard-focused Rich text row, command palette Tours: Open Data table; selected Pages tab and first Cases tab after each; tour-open list and palette spans. |
| tour-tabs-variables | Data table selection and Rich text links variables produce two ordered tabs with Rich text selected; selecting Data table verifies its named case; a second clean launch with an unknown Data table case requires one refusal card and its WARN. |
| tour-tabs-cases-and-close | Select empty in Cases, require rebuilt empty-card text, tour-case and tour-stop case/close/quit; close and reopen with empty still selected; exactly two card-init spans prove reopening kept its card. |
| tour-tabs-own-window | Layout description, cases and Run card in its own window; a distinct PID and native child window, no Tours list claiming the child root, child closed before returning to parent; tour-run PID recorded on its span. |
| tour-tabs-language | Vietnamese Tours labels, search, headings, tags and empty result, English tour titles and descriptions; restore English after closing. |

The catalog fixture snapshots the pinned `tours.rs` and en/vi dev catalogs. Tags apply to own-window tours and the catalog's system-using tours; ordinary page tours have no tag. The existing own-window variable runners remain responsible for their own startup cases.

Trace groups do not serialize their level; checks use the INFO/DEBUG span contract and require the relevant structured group fields. A later `fields recorded` line supplies the own-window PID. Global ERROR classification remains enabled through the shared report harness. Search markers must be absent from final streams. List-only runs reject tour-init spans.

Local unit tests exercise positive and corrupted AT-SPI/UIA evidence, missing routes, stop reasons, refusal cards, delayed PID fields and lazy initialization. Native Linux and Windows desktop execution is pending CI; macOS unit results do not establish those desktop outcomes. Session restoration, all side effects, arbitrary own-window cases, and all tour interactions are outside these six cases.


Run 50265084100 follow-up: The native root tab is yard while its body is Tours. Row names/descriptions are primary row text; Windows descriptions come from UIA FullDescription, not HelpText. Linux pointer bounds use the PID-owned X11 window geometry because AT-SPI frame bounds are -1. Tag appearance remains screenshot evidence. Anonymous native label defects remain failures for later text checks. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.


Round 3: AT-SPI snapshots now record a separate `text` field using `Atspi.Text.get_character_count` and `Atspi.Text.get_text` with the explicit end offset. Static label checks consume `text`, independently of an empty Name or Value. Editable fields retain their value checks. Empty Text content still fails and the snapshot is saved; no text is reconstructed from the catalog or screenshot. The 22 round-two label defect entries are withdrawn because their dumps do not establish empty Text content. Native reruns are required to judge the new observations.

The explicit Text field also restores native tag checks for Own window and Uses the system; row titles and descriptions still come from their native row metadata.


S47 runner update, YARD `48c093677deb99581dc9036ce06b6eb1563c2d93`:

- The Tours list is a left side bar view (`Tours` / `Các chuyến tham quan`), not the root; its Activity Bar icon toggle state (Windows UIA `TogglePattern.Current.ToggleState` On/Off, Linux AT-SPI `toggle button` pressed/checked; YARD#87), side bar group ancestry, and side-bar-filling row geometry are checked on both Linux and Windows.
- The root has no tab; closing the last page removes `Pages`, restores plain window title `yard` in the title bar and the root hint (`Choose a tour in the Tours side bar` / vi), and clears row selection.
- With page-tour variables set (`tour-tabs-variables`, `unknown`), the Tours side bar starts closed while its Activity Bar icon stays present and `tour-list-view` is not built on startup.
- Own-window children (`LAYOUT_TOUR=card`) register no Tours list, Tours Activity Bar icon, or Activity Bar.
