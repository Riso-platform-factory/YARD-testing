"""AT-SPI inspection, focus identity, bounds, and pointer helper for window-bars."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from atspi_text import read_atspi_text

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
    desc = node.get_description() or ""
    state = node.get_state_set()
    bounds = None
    comp = node.get_component_iface()
    if comp is not None:
        ext = comp.get_extents(Atspi.CoordType.SCREEN)
        bounds = {"x": ext.x, "y": ext.y, "w": ext.width, "h": ext.height}
    text = None
    text_iface = node.get_text_iface()
    if text_iface is not None:
        try:
            text = read_atspi_text(node, Atspi)
        except GLib.Error:
            text = None
    obj_path = getattr(node, "path", None) or "/".join(str(p) for p in path)
    return {
        "identity": f"{obj_path}@{'.'.join(str(p) for p in path)}",
        "role": role,
        "name": name,
        "description": desc,
        "text": text,
        "focused": state.contains(Atspi.StateType.FOCUSED),
        "expanded": state.contains(Atspi.StateType.EXPANDED),
        "selected": state.contains(Atspi.StateType.SELECTED),
        "bounds": bounds,
    }


def matches(info, name=None, prefix=None, role=None, not_role=None):
    if name is not None and info["name"] != name:
        return False
    if prefix is not None and not info["name"].startswith(prefix):
        return False
    if role is not None and info["role"] not in role.split(","):
        return False
    if not_role is not None and info["role"] in not_role.split(","):
        return False
    return True


def find_node(pid, *, name=None, prefix=None, role=None, not_role=None, timeout=6.0):
    deadline = time.monotonic() + timeout
    seen = set()
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                info = describe(node, path)
                if info["name"]:
                    seen.add((info["role"], info["name"]))
                if matches(info, name=name, prefix=prefix, role=role, not_role=not_role):
                    return info, node
            except GLib.Error:
                continue
        time.sleep(0.1)
    raise SystemExit(
        f"AT-SPI node not found (name={name!r}, prefix={prefix!r}, role={role!r}, not_role={not_role!r}); "
        f"seen={sorted(seen)[:50]}"
    )


def wait_absent(pid, *, name=None, prefix=None, role=None, not_role=None, timeout=6.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = False
        any_nodes = False
        for node, path in iter_app_nodes(pid):
            try:
                any_nodes = True
                info = describe(node, path)
                if matches(info, name=name, prefix=prefix, role=role, not_role=not_role):
                    found = True
                    break
            except GLib.Error:
                continue
        if any_nodes and not found:
            return
        time.sleep(0.1)
    raise SystemExit(
        f"AT-SPI node remained present (name={name!r}, prefix={prefix!r}, role={role!r}, not_role={not_role!r})"
    )


def current_focus(pid, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                if node.get_state_set().contains(Atspi.StateType.FOCUSED):
                    return describe(node, path)
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(f"No AT-SPI focused node for PID {pid}")


def wait_focus(pid, *, name=None, role=None, identity=None, timeout=5.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                if not node.get_state_set().contains(Atspi.StateType.FOCUSED):
                    continue
                info = describe(node, path)
                last = info
                if name is not None and info["name"] != name:
                    continue
                if role is not None and info["role"] not in role.split(","):
                    continue
                if identity is not None and info["identity"] != identity:
                    continue
                return info
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(
        f"Timed out waiting for focus (name={name!r}, role={role!r}, identity={identity!r}); last={last}"
    )


def wait_text(pid, *, name=None, role=None, expected="", timeout=6.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                info = describe(node, path)
                if not matches(info, name=name, role=role):
                    continue
                last = info
                if info.get("text") == expected:
                    return info
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(
        f"Timed out waiting for text {expected!r} (name={name!r}, role={role!r}); last={last}"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "op",
        choices=("find", "absent", "click", "hover", "focus", "wait-focus", "wait-text", "window-bounds"),
    )
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--name")
    parser.add_argument("--prefix")
    parser.add_argument("--role")
    parser.add_argument("--not-role")
    parser.add_argument("--identity")
    parser.add_argument("--value")
    parser.add_argument("--timeout", type=float, default=6.0)
    args = parser.parse_args()

    if args.op == "find":
        info, _ = find_node(
            args.pid, name=args.name, prefix=args.prefix,
            role=args.role, not_role=args.not_role, timeout=args.timeout,
        )
        print(json.dumps(info))
    elif args.op == "absent":
        wait_absent(
            args.pid, name=args.name, prefix=args.prefix,
            role=args.role, not_role=args.not_role, timeout=args.timeout,
        )
        print(json.dumps({"absent": args.name or args.prefix}))
    elif args.op == "click":
        info, _ = find_node(
            args.pid, name=args.name, prefix=args.prefix,
            role=args.role, not_role=args.not_role, timeout=args.timeout,
        )
        b = info["bounds"]
        if not b or b["w"] <= 0 or b["h"] <= 0:
            raise SystemExit(f"No bounds for click on {info}")
        cx, cy = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
        subprocess.run(["xdotool", "mousemove", str(cx), str(cy), "click", "1"], check=True, timeout=5)
        print(json.dumps(info))
    elif args.op == "hover":
        info, _ = find_node(
            args.pid, name=args.name, prefix=args.prefix,
            role=args.role, not_role=args.not_role, timeout=args.timeout,
        )
        b = info["bounds"]
        if not b or b["w"] <= 0 or b["h"] <= 0:
            raise SystemExit(f"No bounds for hover on {info}")
        cx, cy = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
        subprocess.run(["xdotool", "mousemove", str(cx), str(cy)], check=True, timeout=5)
        print(json.dumps(info))
    elif args.op == "focus":
        print(json.dumps(current_focus(args.pid, args.timeout)))
    elif args.op == "wait-focus":
        print(json.dumps(wait_focus(
            args.pid, name=args.name, role=args.role, identity=args.identity, timeout=args.timeout,
        )))
    elif args.op == "wait-text":
        print(json.dumps(wait_text(
            args.pid, name=args.name, role=args.role, expected=args.value or "", timeout=args.timeout,
        )))
    elif args.op == "window-bounds":
        frame_bounds = None
        min_x = min_y = None
        max_x = max_y = None
        for node, path in iter_app_nodes(args.pid):
            try:
                info = describe(node, path)
                b = info["bounds"]
                if not b or b["w"] <= 0 or b["h"] <= 0:
                    continue
                if node.get_role() == Atspi.Role.FRAME:
                    frame_bounds = b
                    break
                x0, y0 = b["x"], b["y"]
                x1, y1 = x0 + b["w"], y0 + b["h"]
                min_x = x0 if min_x is None else min(min_x, x0)
                min_y = y0 if min_y is None else min(min_y, y0)
                max_x = x1 if max_x is None else max(max_x, x1)
                max_y = y1 if max_y is None else max(max_y, y1)
            except GLib.Error:
                continue
        if frame_bounds is not None:
            print(json.dumps(frame_bounds))
            return
        if min_x is not None and max_x > min_x and max_y > min_y:
            print(json.dumps({"x": min_x, "y": min_y, "w": max_x - min_x, "h": max_y - min_y}))
            return
        raise SystemExit(f"No valid AT-SPI window bounds found for PID {args.pid}")


if __name__ == "__main__":
    main()
