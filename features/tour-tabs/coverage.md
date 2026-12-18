# Tour tabs (S45)

Pinned YARD: `cec7282a5bbb11de1b51269c5345f73c52662350`.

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
