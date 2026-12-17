"""Judge native tree observations and the independent GPUI dump."""

import json
import re
from pathlib import Path
import sys

TITLE = "yard"  # The pinned app/yard/product.toml supplies the window title.
SAMPLE = "A11y tour fixture 62e9"
BUTTONS = ("Refresh", "Close Details", "Select next choice", "Open About",
           "Show info toast", "Show error toast", "Dump tree")

# AccessKit maps these roles onto each platform's native vocabulary.
ROLES = {
    "linux": {
        "window": ("frame", "window"),
        "button": ("push button",),
        "edit": ("entry", "text"),
        "tabs": ("page tab list",),
        "tab": ("page tab",),
        "list": ("list", "list box"),
        "option": ("list item",),
        "dialog": ("dialog",),
        "alert": ("alert", "notification"),
        "status": ("status bar",),
    },
    "windows": {
        "window": ("Window",),
        "button": ("Button",),
        "edit": ("Edit", "Text"),
        "tabs": ("Tab",),
        "tab": ("TabItem",),
        "list": ("List",),
        "option": ("ListItem",),
        "dialog": ("Window",),
        "alert": ("Text",),
        "status": ("StatusBar",),
    },
}


class ObservationError(Exception):
    pass


def describe(node):
    name = f" {node['name']!r}" if node["name"] else ""
    return f"{node['role']}{name}"


def below(nodes, node, parent):
    index = node["parent"]
    while index is not None:
        if index == parent["id"]:
            return True
        index = nodes[index]["parent"]
    return False


def palette_state(system, nodes):
    """Read native sibling order; never sort children to make the check pass."""
    roles = ROLES[system]
    dialogs = [n for n in nodes if n['name'] == 'Command palette' and n['role'] in roles['dialog']]
    if len(dialogs) != 1:
        raise ObservationError('Expected one native Command palette dialog.')
    dialog = dialogs[0]
    inputs = [n for n in nodes if below(nodes, n, dialog) and n['name'] == 'Command'
              and n['role'] in roles['edit']]
    lists = [n for n in nodes if below(nodes, n, dialog) and n['role'] in roles['list']]
    if len(inputs) != 1 or len(lists) != 1:
        raise ObservationError('Palette needs one Command input and one native results listbox.')
    options = [n for n in nodes if below(nodes, n, dialog) and n['role'] in roles['option']]
    if not options or any(n['parent'] != lists[0]['id'] or below(nodes, n, inputs[0]) for n in options):
        raise ObservationError('Every option must belong directly to the listbox, never the input.')
    names = [n['name'] for n in options]
    identities = [n.get('native_id') for n in options]
    if (None in identities or len(set(identities)) != len(identities)
            or any(not name.strip() for name in names)):
        raise ObservationError('Each named command must appear exactly once under the listbox.')
    # posinset/PositionInSet is supplied by the app in result order, independently
    # of the native sibling order where F1 moved drawn rows before synthetic rows.
    if any(n.get('position') != index + 1 or n.get('size') != len(options)
           for index, n in enumerate(options)):
        raise ObservationError('Native listbox child order disagrees with result position/size metadata.')
    drawn = [n for n in options if palette_visible(n, lists[0])]
    if any(left['bounds'][1] >= right['bounds'][1] for left, right in zip(drawn, drawn[1:])):
        raise ObservationError('Native sibling order disagrees with the drawn rows top-to-bottom.')
    selected = [n for n in options if n['selected'] is True]
    if len(selected) != 1:
        raise ObservationError('Palette must have exactly one selected option.')
    if not selected[0]['focused']:
        raise ObservationError('Selected option must expose native active-descendant focus.')
    return options, selected[0]


def palette_visible(option, listbox):
    """Synthetic leaves have no positive bounds; clip drawn rows to the listbox."""
    x, y, width, height = option.get('bounds', [0, 0, 0, 0])
    left, top, box_width, box_height = listbox.get('bounds', [0, 0, 0, 0])
    return (width > 0 and height > 0 and box_width > 0 and box_height > 0
            and x < left + box_width and x + width > left
            and y < top + box_height and y + height > top)


def palette_plan(system, nodes):
    options, selected = palette_state(system, nodes)
    listbox = next(n for n in nodes if n['id'] == options[0]['parent'])
    visible = [n for n in options if palette_visible(n, listbox)]
    if not visible or visible != options[:len(visible)] or len(visible) == len(options):
        raise ObservationError(f'Cannot prove scrolling: {len(options)} commands, {len(visible)} drawn; '
                               'need an initial visible prefix plus at least one offscreen command.')
    if selected != options[0]:
        raise ObservationError('Empty query must initially select the first result.')
    target = options[len(visible)]
    # A literal ASCII word is safe for both xdotool type and SendKeys and must
    # preserve the chosen target even if fuzzy matching returns other commands.
    words = re.findall(r'[A-Za-z]{3,}', target['name'])
    if not words:
        raise ObservationError('Selected command provides no literal word for the filter check.')
    return dict(down=len(visible), target=target['name'], filter=max(words, key=len))


def check_palette_scroll(system, phase, nodes, initial):
    options, selected = palette_state(system, nodes)
    baseline, _ = palette_state(system, initial)
    plan = palette_plan(system, initial)
    names = [n['name'] for n in options]
    expected = [n['name'] for n in baseline]
    if phase in ('scrolled', 'cleared') and names != expected:
        raise ObservationError('Native result order changed from the empty-query baseline.')
    if phase == 'scrolled':
        listbox = next(n for n in nodes if n['id'] == selected['parent'])
        if (selected['name'] != plan['target'] or selected['position'] != plan['down'] + 1
                or not palette_visible(selected, listbox)):
            raise ObservationError('Down did not draw and select the initially offscreen target.')
    elif phase == 'filtered':
        if plan['target'] not in names or not set(names).issubset(expected):
            raise ObservationError('Filtered results lost the target or contain an unknown command.')
        if len(names) >= len(expected):
            raise ObservationError('Typing the filter did not narrow the result set.')
        if selected != options[0]:
            raise ObservationError('Filtering must select the first matching command.')
    elif phase == 'cleared':
        if selected != options[0]:
            raise ObservationError('Clearing the filter must select the first result.')
    else:
        raise ValueError(f'Unknown palette scroll phase {phase!r}')
    print(f'OS observation [palette-{phase}] {len(options)} unique listbox children in result order; '
          f'selected native focus={selected["name"]!r}; no input-owned options.', flush=True)


def check(system, phase, nodes):
    roles = ROLES[system]
    notes, failures = [], []

    def expect(condition, detail):
        if not condition:
            failures.append(detail)

    def find(name=None, role=None, parent=None):
        candidates = [node for node in nodes if (name is None or node["name"] == name)
                      and (parent is None or below(nodes, node, parent))]
        found = next((node for node in candidates if node["role"] in roles[role]), None)
        if found is None:
            seen = ", ".join(describe(n) for n in candidates) or "none"
            if name is None:
                seen = ", ".join(dict.fromkeys(n["role"] for n in candidates)) or "none"
            failures.append(f"Expected {role} {name or ''}; observed {seen}.")
        return found

    def record(*items):
        notes.extend(describe(item) for item in items if item is not None)

    if phase == "tree":
        window = nodes[0]
        record(window)
        expect(window["name"] == TITLE and window["role"] in roles["window"],
               f"Expected a window named {TITLE!r}; observed {describe(window)}.")
        record(*(find(label, "button") for label in BUTTONS))
        record(find("Name", "edit"))
        overview, details = (find("Overview", "tab"), find("Details", "tab"))
        tabs = next((node for node in nodes if node["role"] in roles["tabs"]
                     and overview and details and below(nodes, overview, node)
                     and below(nodes, details, node)), None)
        record(tabs)
        expect(tabs is not None, "Overview and Details must share one tab list.")
        for tab, position in ((overview, 1), (details, 2)):
            if tab is None:
                continue
            pair = tab.get("position"), tab.get("size")
            notes.append(f"{describe(tab)} {pair[0]} of {pair[1]}, selected={tab['selected']}")
            expect(pair == (position, 2),
                   f"{tab['name']} should be {position} of 2; observed {pair[0]} of {pair[1]}.")
            expect(tab["selected"] is (position == 1), f"{tab['name']} has the wrong selection state.")
        first = find("First choice", "option")
        if first:
            owner = next((node for node in nodes if node["role"] in roles["list"]
                          and below(nodes, first, node)), None)
            record(owner)
            notes.append(f"{describe(first)}, selected={first['selected']}")
            expect(owner is not None and first["selected"] is True,
                   "First choice must be a selected option within a list.")
    elif phase in ("about", "palette"):
        title = "About" if phase == "about" else "Command palette"
        dialog = find(title, "dialog")
        record(dialog)
        if dialog:
            focus = [node for node in nodes if node["focused"]]
            notes.append("focus=" + (", ".join(map(describe, focus)) or "none"))
            if system == "windows":
                expect(dialog.get("aria") == "dialog", f"{title} must expose UIA ARIA role dialog.")
                notes.append(f"UIA Window with AriaRole={dialog.get('aria')} identifies the dialog")
            if phase == "about":
                record(find("Close", "button", dialog))
                expect(any(node == dialog or below(nodes, node, dialog) for node in focus),
                       "Focus must be on or inside About.")
            else:
                command = find("Command", "edit", dialog)
                record(command)
                options = [node for node in nodes if below(nodes, node, dialog)
                           and node["role"] in roles["option"]]
                selected = [node for node in options if node["selected"] is True]
                # AccessKit reports an active descendant as native focus while
                # the command input retains keyboard focus.
                expect(command is not None and (command['focused'] or any(
                    node['focused'] for node in selected)),
                    'Command or its selected active descendant must hold platform focus.')
                if options:
                    notes.append(f"{len(options)} {options[0]['role']} options: "
                                 + ", ".join(node["name"] for node in options))
                if selected:
                    notes.append("selected=" + ", ".join(node["name"] for node in selected))
                expect(len(options) >= 2 and all(node["name"].strip() for node in options)
                       and len(selected) == 1, "Palette must expose named command options and one selection.")
    elif phase == "error-toast-closed":
        expect(not any(node['name'] == 'Error from the tour' for node in nodes),
               'Dismiss left the error toast in the tree.')
        if not failures:
            notes.append('Dismiss removed the error toast before showing information')
    elif phase == "about-closed":
        expect(not any(node["name"] == "About" and node["role"] in roles["dialog"]
                       for node in nodes), "Escape left the About dialog in the tree.")
        if not failures:
            notes.append("Escape removed About from the tree")
    elif phase in ("error-toast", "info-toast"):
        error = phase == "error-toast"
        message = "Error from the tour" if error else "Information from the tour"
        toast = find(message, "alert" if error else "status")
        record(toast)
        if toast and error and system == "windows":
            live, aria = toast.get("live"), toast.get("aria")
            notes.append(f"UIA Text with LiveSetting={live}, AriaRole={aria} identifies the alert")
            expect(live == 2 or aria == "alert",
                   "UIA Text needs Assertive LiveSetting or AriaRole alert to identify the alert.")
        dismiss = find("Dismiss", "button")
        record(dismiss)
        if toast and error and system == "linux" and toast["role"] == "notification":
            notes.append("AT-SPI notification is the adapter's Alert role")
        if toast and dismiss:
            expect(not below(nodes, dismiss, toast), "Dismiss is inside the toast message node.")
    else:
        raise ValueError(f"Unknown accessibility observation {phase!r}")

    if notes:
        print(f"OS observation [{phase}] " + "; ".join(notes), flush=True)
    if failures:
        raise ObservationError(" ".join(failures))


def check_dump(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    root = data["nodes"].get(data["root"], {}).get("aria", {})
    role, name = root.get("role"), root.get("label")
    print(f"OS observation [dump] GPUI dump root {role} {name!r}", flush=True)
    if (role, name) != ("Window", TITLE):
        raise ObservationError(f"Expected dump root Window {TITLE!r}; observed {role} {name!r}.")


if __name__ == "__main__":
    try:
        if sys.argv[1] == "dump":
            check_dump(Path(sys.argv[2]))
        elif sys.argv[1] == "sample":
            print(SAMPLE)
        elif sys.argv[1] == "sample-length":
            print(len(SAMPLE))
        elif sys.argv[1] == 'palette-plan':
            system, path = sys.argv[2:]
            print(json.dumps(palette_plan(system, json.loads(Path(path).read_text(encoding='utf-8-sig')))))
        elif sys.argv[1] == 'palette-scroll':
            system, phase, path, baseline = sys.argv[2:]
            check_palette_scroll(system, phase,
                json.loads(Path(path).read_text(encoding='utf-8-sig')),
                json.loads(Path(baseline).read_text(encoding='utf-8-sig')))
        else:
            system, phase, path = sys.argv[1:]
            check(system, phase, json.loads(Path(path).read_text(encoding="utf-8-sig")))
    except ObservationError as error:
        raise SystemExit(str(error)) from None
