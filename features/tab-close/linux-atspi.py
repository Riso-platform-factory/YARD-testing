"""AT-SPI helper for inspecting and clicking layout tabs in tab-close (LAYOUT_TOUR=titles)."""

import argparse
import json
import subprocess
import sys
import time

try:
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib
except ImportError as error:
    print(f"AT-SPI runner dependency unavailable: {error}", file=sys.stderr)
    raise SystemExit(77) from None


def iter_app_nodes(pid):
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
        stack = [(app, ())]
        while stack:
            node, path = stack.pop()
            yield node, path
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
                    stack.append((child, path + (idx,)))


def describe(node, path):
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


def list_tabs(pid):
    tabs = []
    for node, path in iter_app_nodes(pid):
        try:
            info = describe(node, path)
            if info["role"] == "page tab" and info["bounds"] and info["bounds"]["w"] > 0:
                tabs.append(info)
        except GLib.Error:
            continue
    tabs.sort(key=lambda t: (t["bounds"]["x"], t["bounds"]["y"]))
    return tabs


def wait_tabs(pid, expected, timeout=8.0):
    deadline = time.monotonic() + timeout
    last = []
    while time.monotonic() < deadline:
        tabs = list_tabs(pid)
        last = [t["name"] for t in tabs]
        if last == expected:
            return tabs
        time.sleep(0.1)
    raise SystemExit(f"Timed out waiting for tabs {expected}; last={last}")


def click_tab(pid, name, timeout=8.0):
    deadline = time.monotonic() + timeout
    last = []
    while time.monotonic() < deadline:
        tabs = list_tabs(pid)
        last = [t["name"] for t in tabs]
        for tab in tabs:
            if tab["name"] == name:
                b = tab["bounds"]
                cx, cy = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
                subprocess.run(["xdotool", "mousemove", str(cx), str(cy), "click", "1"], check=True, timeout=5)
                return tab
        time.sleep(0.1)
    raise SystemExit(f"Tab {name!r} not found; seen={last}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("op", choices=("list", "wait-tabs", "click-tab"))
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--name")
    parser.add_argument("--expected")
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args()

    if args.op == "list":
        print(json.dumps([t["name"] for t in list_tabs(args.pid)]))
    elif args.op == "wait-tabs":
        expected = json.loads(args.expected)
        tabs = wait_tabs(args.pid, expected, timeout=args.timeout)
        print(json.dumps([t["name"] for t in tabs]))
    elif args.op == "click-tab":
        print(json.dumps(click_tab(args.pid, args.name, timeout=args.timeout)))


if __name__ == "__main__":
    main()
