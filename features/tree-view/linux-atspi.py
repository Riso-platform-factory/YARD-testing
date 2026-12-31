"""AT-SPI helper for inspecting and clicking rows in the tree-view edit tour (#183)."""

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


def iter_subtree(root):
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


def find_tree(pid, tree_name):
    Atspi.init()
    desktop = Atspi.get_desktop(0)
    if desktop is None:
        return None
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is None:
            continue
        try:
            if app.get_process_id() != pid:
                continue
        except GLib.Error:
            continue
        for node in iter_subtree(app):
            try:
                if node.get_role_name() == "tree" and (node.get_name() or "") == tree_name:
                    return node
            except GLib.Error:
                continue
    return None


def describe_row(node):
    state = node.get_state_set()
    bounds = None
    comp = node.get_component_iface()
    if comp is not None:
        ext = comp.get_extents(Atspi.CoordType.SCREEN)
        bounds = {"x": ext.x, "y": ext.y, "w": ext.width, "h": ext.height}
    try:
        description = node.get_description() or ""
    except GLib.Error:
        description = ""
    return {
        "name": node.get_name() or "",
        "selected": state.contains(Atspi.StateType.SELECTED),
        "expanded": state.contains(Atspi.StateType.EXPANDED),
        "description": description,
        "bounds": bounds,
    }


def read_rows(pid, tree_name):
    tree = find_tree(pid, tree_name)
    if tree is None:
        raise SystemExit(f"AT-SPI tree {tree_name!r} not found.")
    rows = []
    for node in iter_subtree(tree):
        try:
            if node.get_role_name() == "tree item":
                rows.append(describe_row(node))
        except GLib.Error:
            continue
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("op", choices=("rows", "click-row"))
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--tree", default="Editable projects")
    parser.add_argument("--name")
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args()

    if args.op == "rows":
        print(json.dumps(read_rows(args.pid, args.tree)))
        return

    deadline = time.monotonic() + args.timeout
    seen = []
    while time.monotonic() < deadline:
        tree = find_tree(args.pid, args.tree)
        if tree is not None:
            seen = []
            for node in iter_subtree(tree):
                try:
                    if node.get_role_name() != "tree item":
                        continue
                    info = describe_row(node)
                    seen.append(info["name"])
                    if info["name"] == args.name:
                        b = info["bounds"]
                        if not b or b["w"] <= 0 or b["h"] <= 0:
                            continue
                        cx, cy = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
                        subprocess.run(
                            ["xdotool", "mousemove", str(cx), str(cy), "click", "1"],
                            check=True,
                            timeout=5,
                        )
                        print(json.dumps(info))
                        return
                except GLib.Error:
                    continue
        time.sleep(0.1)
    raise SystemExit(f"AT-SPI tree item {args.name!r} not found in {args.tree!r}; seen={seen}")


if __name__ == "__main__":
    main()
