# managed-config runner coverage

YARD `c228c4fe5236872093029b5725b2b757853c1fbb`.

Linux and Windows now require the Settings page pane and focused search before selecting Theme, Network or Updates. The locked-row name/value/lock reason, absence of edit/reset affordances, editable siblings, refused policy writes, load diagnostics and privacy checks remain. Escape returns to the tour card before the refused-write action. Existing Linux adapter value findings remain failures, pending fresh runner evidence.

A person still checks screen-reader speech, administrator-installed policy locations, layout, and repair of invalid values mixed with managed keys. Historical run notes below describe earlier evidence and do not certify the new pin.

## Earlier coverage and runner findings

# managed-config runner coverage

YARD commit: `c228c4fe5236872093029b5725b2b757853c1fbb` (lead must replace with a full SHA before selection).
Tour: `MANAGED_CONFIG_TOUR`; each case starts with a fresh frame-provided
`YARD_HOME` and `YARD_POLICY_FILE` pointing to the matching upstream tour policy.
The file source exists only in dev builds. No settings file, policy result,
schema, trace, diagnostic message, screenshot, or accessibility node is staged.

Both Linux (AT-SPI) and Windows (raw UI Automation) run:

| Case | Observations required for PASS |
|---|---|
| `managed-config-locked` | Accessible card title, effective theme/proxy and both locks; Open settings; Theme Mode and Network Proxy managed row value and description, no edit/action/reset on the row or detached control with its name; Ui font size remains enabled and editable; Change theme mode produces INFO refusal. |
| `managed-config-invalid` | Accessible card reports ThemeMode refused, one unknown name without naming it, AutomaticUpdates and ProxyUrl applied; one WARN with accepted=2/refused=2 in the policy-load group and product diagnostic log. |
| `managed-config-updates` | Accessible card reports automatic updates off by policy and updater not started; editor has the managed Automatic updates row with Off and no edit/reset; no update-check group. |

All cases require exactly one `managed-config-load{source=file}` and the correct
loaded counts (locked 2/0, invalid 2/2, updates 1/0). The full lifecycle and all
product `*.log` files are scanned for ERROR, policy string values, the proxy
host and unknown policy names, including string values inside fields. Field
names alone are not policy content: `http-configure{proxy=managed}` is a fixed
classification. Boolean
policy values cannot be forbidden as raw words globally: unrelated lifecycle
flags legitimately contain false. Successful cases scan again after stopping
the application. Missing accessibility evidence fails; there is no OCR fallback.
ERROR checks use the frame's shared `scripts/results.py::diagnostic_check`
with lifecycle checking enabled and the existing `scripts/diagnostics.json`
known-issue/environment rules. There are no feature-specific ERROR allowances;
unmatched ERRORs and platform-restart blockers fail the log check. The WARN
count covers the `managed-config-load` lifecycle group and its diagnostic
messages: invalid requires exactly one counted refusal WARN in each stream;
locked/updates require none. Other groups are left to the shared rules, while
privacy continues to scan every line.

Network currently contains only Proxy, and Updates only Automatic; editable
siblings are therefore checked in Theme, without creating artificial siblings.
Updates suppression on Linux/Windows is an observation, not proof of a policy
causing suppression: these platforms currently lack the updater backend.

## Wording at the pinned commit

The editor describes the `updates` section: the section reads **Updates** and the
row **Automatic updates**. Managed values read as the editor's words: booleans
**On**/**Off**, theme Mode **System**/**Dark**/**Light**; the proxy is shown as
written. A handled policy problem is one `WARN` line (`managed-config-load
outcome=… accepted=… refused=…`) in the lifecycle group and in the diagnostic log.
Issue numbers are 0 until the lead opens the issues.

## Hand tests

Retain every action and expectation in the upstream README: dark appearance,
screen-reader managed announcements, visual layout/readability, attempting edits
in the editor, externally changing theme.mode to light without changing effective
appearance, and checking ordinary sibling changes persist. The runner observes
the sibling edit control, not its write/persistence behavior. Confirm on real
Linux and Windows desktops and macOS; native MDM/registry/root-owned policy
sources are outside this dev file-source tour. See the uncommitted root issue
draft for full per-system checklists.


## Windows UIA adapter and YARD#39

The Windows reader uses managed UIA Name, ControlType, IsEnabled and
ValuePattern.Value/IsReadOnly, as in accessibility and form-controls. There is
no managed LegacyIAccessiblePattern fallback. AccessKit description is native
UIA FullDescription (30159), **not HelpText** (placeholder). See
[accesskit_windows 0.34.0 property mappings and roles](https://docs.rs/crate/accesskit_windows/0.34.0/source/src/node.rs)
and the existing form-controls native UIA reader. The raw tree path associates
the native description with the managed snapshot node; name and control type
must agree, and a changing/missing node fails observation rather than inventing
an empty successful result.

YARD#39 at `c228c4fe5236872093029b5725b2b757853c1fbb` exposes the card title
as a heading and the status as a named status node. The shared checks require
the title by exact name and AT-SPI heading / UIA Text role (AccessKit maps
Heading to Text), and announcements by **name** on AT-SPI `status bar` /
UIA `ControlType.StatusBar`. A description or value alone does not satisfy
the announcement check. The main landmark is named **Managed configuration**:
AT-SPI `landmark`, UIA `ControlType.Group`; it cannot replace the title heading.
No application node ids are used. Missing title/status still fails, and all
value, lock, edit/reset, sibling, refusal and log assertions remain required.

Run 6 (`49062479585`) contains the correct names and roles. Windows invalid
and updates timed out at card observation because the reader selected only
UIA Text for announcements. Locked actually reached Theme and Network (their
snapshots show managed values through ValuePattern), then timed out at refusal
for the same reason. It did not time out observing its initial card. Its card
value check had read all names/values/descriptions, so it already found the
status text; the refusal check used the narrower Text-only list. No Windows
snapshot reader or native FullDescription change is needed for these failures.

## Linux managed value finding (run 6)

Linux locked `Theme.json` has a childless AT-SPI `panel` named **Mode**, with
description **Managed by your organization** and empty value. The harness
reads `get_text_iface().get_text(0, -1)` only when Text is supported; this is
not a string hidden in the AT-SPI Value interface. The effective **Dark** is
unavailable to a screen reader on that row. The check remains FAIL with a
specific YARD finding, and the case report identifies the finding from the
actual snapshot and links that evidence while preserving other failures.
Future snapshots also record the actual AT-SPI interfaces and attributes.
No expected value is substituted from policy, card text, pixels, or logs.

Source inspection used YARD's Cargo.lock at `d68dee5` and the matching local
registry sources:

- [accesskit_atspi_common 0.19.1, src/node.rs](https://docs.rs/crate/accesskit_atspi_common/0.19.1/source/src/node.rs):
  Group maps to Panel (line 178), GenericContainer to Section (173).
  `supports_value` (453–455) tests `current_value`, which reads only
  `numeric_value()` (534–536). String `Node::value` does not become Value.
  `supports_text` (449–451) delegates to `supports_text_ranges`.
  `attributes` (408–427) exports placeholder, set position/size and braille
  metadata, with no string-value attribute. `name` (38–44) uses the label
  for Group/GenericContainer, so their value is not appended to the name.
- [accesskit_consumer 0.38.0, src/text.rs](https://docs.rs/crate/accesskit_consumer/0.38.0/source/src/text.rs):
  `supports_text_ranges` (1402–1405) requires a text input, Label, Document or
  Terminal plus text runs; Group/GenericContainer are excluded.
  [src/node.rs](https://docs.rs/crate/accesskit_consumer/0.38.0/source/src/node.rs)
  `label_comes_from_value` (727–729) is true only for Label.
- [accesskit_unix 0.22.1, src/atspi/bus.rs](https://docs.rs/crate/accesskit_unix/0.22.1/source/src/atspi/bus.rs):
  lines 158–165 register Text and Value only if the common adapter advertises
  them. `src/atspi/interfaces/accessible.rs::get_attributes` delegates to the
  common node's attributes; `interfaces/value.rs::current_value` is numeric.
- YARD `extensions/settings_editor/src/editor.rs` lines 342–360 and 876–880
  set the live managed row label, description and string value on a Group node. Its
  internal AccessKit value exists, but the pinned Unix adapter does not expose
  that string for this role. This needs a YARD accessibility representation
  readable through AT-SPI; the runner cannot repair it.

Linux invalid and updates card failures were reader role mismatches, resolved
by reading the status node's name. Updates may next encounter the same missing
managed-row value when it reaches the editor; run 6 never reached that view,
so that remains to be observed in a new live run.

Offline replay of the saved run 6 trees accepts every available card/refusal
and Windows settings snapshot; Linux Theme still fails with the finding above.
This is not a new live run or a full case PASS. After routing ERROR checks
through the shared diagnostic function, the saved X11
`Found no xinput mouse pointers.` environment line and Windows close-time
`window not found` YARD#2 lines are accepted by the existing shared rules.
No allowance was added. All six saved log checks pass after scoping WARN
counts to policy loading and checking private content instead of field names.
The Linux system-events-unavailable WARNs are outside that scope, and the
`http-configure` classification `proxy=managed` contains no policy value.
The Linux managed-value accessibility finding remains a failure.


## Windows Updates selection (run 7)

Run 7 reached `settings-editor-open` but timed out finding the Updates option,
before attempting a click or observing a managed row. The failure screenshot
shows Language selected and all five sections visible, including Updates;
scrolling or a slow managed-row render does not explain this lookup timeout.
The saved locked Theme tree exposes Updates as an exact-name UIA ListItem.
There is no updates editor UIA dump from that run to prove its adapter state.
Unlike locked's `Click-Yard 'Open settings'`, the Ctrl+, path reused the
pre-modal `$script:yardWindow` for discovery. The runner now foregrounds the
shortcut target and reacquires the root from the HWND on every selection retry.
It matches one exact-name ListItem, scrolls via ScrollItem when supported,
selects via SelectionItem or invokes via Invoke when supported, and otherwise
clicks visible UIA bounds. The subsequent live managed-row assertion remains
the proof that the requested content rendered; section discovery is not PASS.

YARD#43's managed value contract is a direct Label child of the managed row.
The checker reads that child's AT-SPI `label` name or UIA `ControlType.Text`
Name, not the Group's string value or a Text/Value interface. It requires
exactly one such child and the exact editor word (Updates: **Off**), retains
the managed description and edit/reset prohibitions, and fails for absent,
ambiguous or incorrect children. The existing Linux childless-row finding
remains valid for pre-fix snapshots. YARD#43 and a fresh Windows/Linux live run
are still needed to validate the complete case; offline checks do not prove it.


S44 navigation now selects Appearance for Theme fields, Network for Proxy, and General for Updates. Report evidence filenames and wave7 managed-row tests follow those page names; field lock/value checks remain the same.


Run 50265084100 follow-up: Runtime and report text reads explicitly use UTF-8 (including BOM handling) on Windows. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.


Round 3: AT-SPI snapshots now record a separate `text` field using `Atspi.Text.get_character_count` and `Atspi.Text.get_text` with the explicit end offset. Static label checks consume `text`, independently of an empty Name or Value. Editable fields retain their value checks. Empty Text content still fails and the snapshot is saved; no text is reconstructed from the catalog or screenshot. The 22 round-two label defect entries are withdrawn because their dumps do not establish empty Text content. Native reruns are required to judge the new observations.
