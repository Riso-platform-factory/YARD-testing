"""AT-SPI helper for inspecting and clicking layout tabs in tab-close (LAYOUT_TOUR=titles)."""

import argparse
import json
import subprocess
import sys
import time

DIALOG_ROLES = {"dialog", "alert"}
BUTTON_ROLES = {"push button", "toggle button"}


def load_atspi():
    try:
        import gi

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi, GLib
    except ImportError as error:
        print(f"AT-SPI runner dependency unavailable: {error}", file=sys.stderr)
        raise SystemExit(77) from None
    return Atspi, GLib


def select_prompt_button(entries, prompt, expected_buttons, answer):
    """Find a unique dialog matching `prompt` containing each expected button once.

    `entries` is an iterable of `(role_name, name, node, descendant_entries)` for
    dialogs, or `(role_name, name, node)` tuples where `select_prompt_button` is
    passed the already-scoped dialog descendants.
    """
    if answer not in expected_buttons:
        raise ValueError(f"answer {answer!r} not in expected buttons {expected_buttons!r}")
    matching_dialogs = [
        entry for entry in entries
        if entry[0] in DIALOG_ROLES and entry[1] == prompt
    ]
    if len(matching_dialogs) != 1:
        raise ValueError(f"expected one dialog {prompt!r}, found {len(matching_dialogs)}")
    descendants = matching_dialogs[0][3]
    buttons = {}
    for label in expected_buttons:
        found = [
            item for item in descendants
            if item[0] in BUTTON_ROLES and item[1] == label
        ]
        if len(found) != 1:
            raise ValueError(f"expected one button {label!r} in dialog {prompt!r}, found {len(found)}")
        buttons[label] = found[0][2]
    return buttons[answer]


def iter_subtree(root, GLib):
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        try:
            count = node.get_child_count()
        except GLib.Error:
            continue
        for idx in range(count - 1, -1, -1):
            try:
                child = node.get_child_at_index(idx)
            except GLib.Error:
                continue
            if child is not None:
                stack.append(child)


def iter_app_nodes(pid, Atspi, GLib):
    Atspi.init()
    desktop = Atspi.get_desktop(0)
    if desktop is None:
        return
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is None:
            continue
        try:
            if app.get_process_id() != pid:
                continue
        except GLib.Error:
            continue
        for node in iter_subtree(app, GLib):
            yield node, ()


def describe(node, path, Atspi):
    role = node.get_role_name() or ""
    name = node.get_name() or ""
    state = node.get_state_set()
    bounds = None
    comp = node.get_component_iface()
    if comp is not None:
        ext = comp.get_extents(Atspi.CoordType.SCREEN)
        bounds = {"x": ext.x, "y": ext.y, "w": ext.width, "h": ext.height}
    return {
        "role": role,
        "name": name,
        "selected": state.contains(Atspi.StateType.SELECTED),
        "focused": state.contains(Atspi.StateType.FOCUSED),
        "bounds": bounds,
    }


def list_tabs(pid, Atspi, GLib):
    tabs = []
    for node, path in iter_app_nodes(pid, Atspi, GLib):
        try:
            info = describe(node, path, Atspi)
            if info["role"] == "page tab" and info["bounds"] and info["bounds"]["w"] > 0:
                tabs.append(info)
        except GLib.Error:
            continue
    tabs.sort(key=lambda t: (t["bounds"]["x"], t["bounds"]["y"]))
    return tabs


def wait_tabs(pid, expected, Atspi, GLib, timeout=8.0):
    deadline = time.monotonic() + timeout
    last = []
    while time.monotonic() < deadline:
        tabs = list_tabs(pid, Atspi, GLib)
        last = [t["name"] for t in tabs]
        if last == expected:
            return tabs
        time.sleep(0.1)
    raise SystemExit(f"Timed out waiting for tabs {expected}; last={last}")


def click_tab(pid, name, Atspi, GLib, timeout=8.0):
    deadline = time.monotonic() + timeout
    last = []
    while time.monotonic() < deadline:
        tabs = list_tabs(pid, Atspi, GLib)
        last = [t["name"] for t in tabs]
        for tab in tabs:
            if tab["name"] == name:
                b = tab["bounds"]
                cx, cy = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
                subprocess.run(["xdotool", "mousemove", str(cx), str(cy), "click", "1"], check=True, timeout=5)
                return tab
        time.sleep(0.1)
    raise SystemExit(f"Tab {name!r} not found; seen={last}")


def answer_prompt(pid, prompt, expected_buttons, answer, Atspi, GLib, timeout=8.0):
    deadline = time.monotonic() + timeout
    last_error = f"dialog {prompt!r} not observed"
    while time.monotonic() < deadline:
        dialogs = []
        for node, _ in iter_app_nodes(pid, Atspi, GLib):
            try:
                role = node.get_role_name() or ""
                if role not in DIALOG_ROLES:
                    continue
                name = node.get_name() or ""
                descendants = []
                for child in iter_subtree(node, GLib):
                    try:
                        descendants.append((child.get_role_name() or "", child.get_name() or "", child))
                    except GLib.Error:
                        continue
                dialogs.append((role, name, node, descendants))
            except GLib.Error:
                continue
        try:
            button = select_prompt_button(dialogs, prompt, expected_buttons, answer)
            action = button.get_action_iface()
            if action is not None and action.do_action(0):
                return {"prompt": prompt, "buttons": expected_buttons, "answered": answer}
            last_error = f"button {answer!r} in dialog {prompt!r} has no invocable AT-SPI action"
        except (GLib.Error, ValueError) as error:
            last_error = str(error)
        time.sleep(0.1)
    raise SystemExit(f"Timed out answering prompt {prompt!r} with {answer!r}: {last_error}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("op", choices=("list", "wait-tabs", "click-tab", "answer-prompt"))
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--name")
    parser.add_argument("--expected")
    parser.add_argument("--prompt")
    parser.add_argument("--buttons")
    parser.add_argument("--answer")
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args()

    Atspi, GLib = load_atspi()
    if args.op == "list":
        print(json.dumps([t["name"] for t in list_tabs(args.pid, Atspi, GLib)]))
    elif args.op == "wait-tabs":
        expected = json.loads(args.expected)
        tabs = wait_tabs(args.pid, expected, Atspi, GLib, timeout=args.timeout)
        print(json.dumps([t["name"] for t in tabs]))
    elif args.op == "click-tab":
        print(json.dumps(click_tab(args.pid, args.name, Atspi, GLib, timeout=args.timeout)))
    elif args.op == "answer-prompt":
        buttons = json.loads(args.buttons)
        print(json.dumps(answer_prompt(args.pid, args.prompt, buttons, args.answer, Atspi, GLib, timeout=args.timeout)))


if __name__ == "__main__":
    main()
