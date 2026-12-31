# tree-view runner coverage

YARD `7284e0bcb86a7eae6d3fa93cebc397afcf269987`; `TREE_VIEW_TOUR`; target `tree_view_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `tree-view-large-reveal`: Expands all 100000 nodes and clicks Workspace 1. Four Down keys must request indices 1, 2, 3, 4; the first rendered row (by its name) and the built-range start must advance by zero or one row. Any WARN or ERROR in the lifecycle trace fails the checkpoint.

- `tree-view-large-smoke` (`large`): [{"click": "Expand all"}, {"trace": {"group": "tree-expand-all", "fields": {}}}, {"click": "Jump to deep node"}, {"click": "Collapse all"}, {"trace": {"group": "tree-collapse-all", "fields": {}}}, {"click": "Indent guides"}, {"screen": "Guides off"}]
- `tree-view-lazy-smoke` (`lazy`): startup observation only; no interaction is certified.
- `tree-view-selection-smoke` (`selection`): startup observation only; no interaction is certified.
- `tree-view-empty-smoke` (`empty`): [{"click": "Remove active"}, {"trace": {"group": "tree-set-roots", "fields": {}}}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `tree-view-large-reveal`: Expands all 100000 nodes and clicks Workspace 1. Four Down keys must request indices 1, 2, 3, 4; the first rendered row (by its name) and the built-range start must advance by zero or one row. Any WARN or ERROR in the lifecycle trace fails the checkpoint.

- `tree-view-large-smoke` (`large`): [{"click": "Expand all"}, {"trace": {"group": "tree-expand-all", "fields": {}}}, {"click": "Jump to deep node"}, {"click": "Collapse all"}, {"trace": {"group": "tree-collapse-all", "fields": {}}}, {"click": "Indent guides"}, {"screen": "Guides off"}]
- `tree-view-lazy-smoke` (`lazy`): startup observation only; no interaction is certified.
- `tree-view-selection-smoke` (`selection`): startup observation only; no interaction is certified.
- `tree-view-empty-smoke` (`empty`): [{"click": "Remove active"}, {"trace": {"group": "tree-set-roots", "fields": {}}}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `large` | Press "Expand all", scroll with the wheel and the scrollbar, press "Jump to deep node" and narrow the window; then press "Collapse all"; turn "Indent guides" off and on. | 100,000 nodes over several levels scroll smoothly; the status line's built range stays short. Chevrons show on branches only and labels line up; indent guides run under open branches and highlight the active row's branch. In a narrow window, deep rows still show their chevron and the start of their label. `tree-expand{depth, lazy}` and `tree-collapse{depth, hidden_rows}` at `debug`. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `lazy` | Open "Projects", "Empty folder", "Slow folder", and "Failing folder"; close "Slow folder" while it loads; click the error row; click "Projects" and press its "Reload Projects" button. | A muted "Loading…" row while a folder loads, then its children; the empty folder shows none and stays a folder. Closing the slow folder cancels its load (opening it again starts a new one). The failing folder shows an error row; retrying succeeds. `tree-load-children{depth}` with loaded, cancelled, or failed; no folder name or error text in the log. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `selection` | In each tree (Single, Multiple, None), click, `shift`-click, and `cmd`-click (`ctrl`-click elsewhere); `tab` in and use arrows, `left`/`right`, `home`/`end`, `pageup`/`pagedown`, `space`, `enter`, `*`, and `shift` with arrows; type the start of a label, wait, and type again; press `escape`. | Arrows move the active row only; `space` and clicks select; `shift` extends in Multiple; None never selects. `right` opens a branch or moves to its first child, `left` closes it or moves to the parent. `*` opens every sibling branch. Typing jumps to the next visible label that starts with the letters, wrapping, and a pause starts over. Closing a branch with selected children removes them from the selection. The status line names the selected nodes (a short list), the active node, and the last event. Keys do not reach the window. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `empty` | Look at the empty tree; `tab` into the one-node tree; press "Remove active". | The empty tree shows its muted text. Removing the only node leaves an empty tree, and focus stays on it. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| Accessibility (with `large` and `selection`) | Read the tree with VoiceOver (macOS), Accessibility Insights (Windows), or Accerciser (Linux). | A tree named after the tour; built rows as tree items with their labels, levels, positions, open or closed, and selected; the active row's description says what the adapters drop. Rows that are not built are not in the tree. The pinned adapters do not pass every property (see the contract). | Hand: roles, properties and announcements remain |

## Run 1 harness corrections

The run 1 failure audit is recorded outside this public repository. These are the final configured observations; expected content and diagnostic failures remain required.

- `tree-view-large-smoke`: [{"click": "Expand all"}, {"trace": {"group": "tree-expand-all", "fields": {}}}, {"click": "Jump to deep node"}, {"click": "Collapse all"}, {"trace": {"group": "tree-collapse-all", "fields": {}}}, {"click": "Indent guides"}, {"screen": "Guides off"}]
- `tree-view-empty-smoke`: [{"focus": "One node"}, {"key": "Down"}, {"click": "Remove active"}, {"trace": {"group": "tree-set-roots", "fields": {}, "group_fields": {"roots": 0}}}, {"screen": "0 nodes"}]

## Run 2 harness correction

`tree-view-empty-smoke`: [{"pointer": "The only node"}, {"click": "Remove active"}, {"trace": {"group": "tree-set-roots", "group_fields": {"roots": 0}}}, {"screen": "0 nodes"}]

## Reveal rule checkpoints

The new reveal case runs on Linux and Windows. Checkpoints retry fresh screenshots and OCR before sending further input, and keep the screenshots, OCR text, and parsed observations in local case evidence. These three features opt into `yard_ui=trace` through `lifecycle_trace_targets`; the previous debug level hid reveal lines. Trace checks use only TRACE lines inside `app-running`. No row names or values are expected in the trace.

A person still checks the look of the scroll, smoothness during wheel and scrollbar use, and a screen reader reading the active row. The runner checks discrete rendered states, not animation or spoken announcements. Runner evidence must be collected again at this pin.
