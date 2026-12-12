# managed-config runner coverage

YARD commit: `e24c4a632dbfeeb2a557354ae2c9625242f28a41` (lead must replace with a full SHA before selection).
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
