# managed-config runner coverage

YARD commit: `53710b94b8b4c8bcbfda930beca9d48dbdcc418d` (lead must replace with a full SHA before selection).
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
host and unknown policy names; policy value/proxy fields are rejected. Boolean
policy values cannot be forbidden as raw words globally: unrelated lifecycle
flags legitimately contain false. Successful cases scan again after stopping
the application. Missing accessibility evidence fails; there is no OCR fallback.
The frame also checks diagnostic errors, but this feature permits no known ERROR.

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


## Windows UIA adapter and pending YARD#39

The Windows reader uses managed UIA Name, ControlType, IsEnabled and
ValuePattern.Value/IsReadOnly, as in accessibility and form-controls. There is
no managed LegacyIAccessiblePattern fallback. AccessKit description is native
UIA FullDescription (30159), **not HelpText** (placeholder). See
[accesskit_windows 0.34.0 property mappings and roles](https://docs.rs/crate/accesskit_windows/0.34.0/source/src/node.rs)
and the existing form-controls native UIA reader. The raw tree path associates
the native description with the managed snapshot node; name and control type
must agree, and a changing/missing node fails observation rather than inventing
an empty successful result.

YARD#39 will expose the card title as a heading and status as readable text;
the observed Linux tree lacked both. The shared checks require the title by
exact name and AT-SPI heading / UIA Text role (AccessKit maps Heading to Text),
and status by name on AT-SPI text/static/label or UIA Text. They do not depend
on application node ids, and missing title/status still fails. All value, lock,
edit/reset, sibling, refusal and log assertions remain required.
