"""Judge native tree observations and the independent GPUI dump."""

import json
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
                expect(command is not None and command["focused"], "Command must hold platform focus.")
                options = [node for node in nodes if below(nodes, node, dialog)
                           and node["role"] in roles["option"]]
                selected = [node for node in options if node["selected"] is True]
                if options:
                    notes.append(f"{len(options)} {options[0]['role']} options: "
                                 + ", ".join(node["name"] for node in options))
                if selected:
                    notes.append("selected=" + ", ".join(node["name"] for node in selected))
                expect(len(options) >= 2 and all(node["name"].strip() for node in options)
                       and len(selected) == 1, "Palette must expose named command options and one selection.")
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
        else:
            system, phase, path = sys.argv[1:]
            check(system, phase, json.loads(Path(path).read_text(encoding="utf-8-sig")))
    except ObservationError as error:
        raise SystemExit(str(error)) from None
