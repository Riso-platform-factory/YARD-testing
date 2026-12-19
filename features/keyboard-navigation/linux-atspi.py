"""AT-SPI focus identity, bounds, and interaction helper for keyboard-navigation."""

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
    focused = state.contains(Atspi.StateType.FOCUSED)
    selected = state.contains(Atspi.StateType.SELECTED)
    bounds = None
    comp = node.get_component_iface()
    if comp is not None:
        ext = comp.get_extents(Atspi.CoordType.SCREEN)
        bounds = {"x": ext.x, "y": ext.y, "w": ext.width, "h": ext.height}
    text_val = None
    text_iface = node.get_text_iface()
    if text_iface is not None:
        try:
            text_val = Atspi.Text.get_text(text_iface, 0, -1)
        except GLib.Error:
            pass
    # Prefer the AT-SPI D-Bus object path when available; include tree index path too.
    obj_path = getattr(node, "path", None) or "/".join(str(p) for p in path)
    return {
        "identity": f"{obj_path}@{'.'.join(str(p) for p in path)}",
        "path": list(path),
        "role": role,
        "name": name,
        "focused": focused,
        "selected": selected,
        "bounds": bounds,
        "text": text_val,
    }


def current_focus(pid, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                if node.get_state_set().contains(Atspi.StateType.FOCUSED):
                    return describe(node, path)
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(f"No AT-SPI focused node found for PID {pid} within {timeout}s.")


def wait_focus(pid, *, name=None, role=None, identity=None, not_identity=None, timeout=5.0):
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
                if not_identity is not None and info["identity"] == not_identity:
                    continue
                return info
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(
        f"Timed out waiting for AT-SPI focus (name={name!r}, role={role!r}, "
        f"identity={identity!r}, not_identity={not_identity!r}); last={last}"
    )


def find_control(pid, name, role=None, timeout=5.0, expected_text=None):
    deadline = time.monotonic() + timeout
    seen = set()
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                n = node.get_name() or ""
                r = node.get_role_name() or ""
                if n:
                    seen.add((r, n))
                if n == name and (role is None or r in role.split(",")):
                    info = describe(node, path)
                    if expected_text is None or info["text"] == expected_text:
                        return info
            except GLib.Error:
                continue
        time.sleep(0.1)
    raise SystemExit(f"AT-SPI control name={name!r} role={role!r} not found; seen={sorted(seen)[:40]}")


def crop_region(bounds, out_path, pad=6):
    x = max(0, bounds["x"] - pad)
    y = max(0, bounds["y"] - pad)
    w = bounds["w"] + 2 * pad
    h = bounds["h"] + 2 * pad
    if w <= 0 or h <= 0:
        raise SystemExit(f"Invalid bounds for crop: {bounds}")
    subprocess.run(
        ["import", "-window", "root", "-crop", f"{w}x{h}+{x}+{y}", str(out_path)],
        check=True,
        timeout=8,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("op", choices=("focus", "wait-focus", "find", "click", "crop-control", "crop-focus"))
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--name")
    parser.add_argument("--role")
    parser.add_argument("--identity")
    parser.add_argument("--not-identity")
    parser.add_argument("--out")
    parser.add_argument("--text", default=None)
    parser.add_argument("--pad", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args()

    if args.op == "focus":
        print(json.dumps(current_focus(args.pid, args.timeout)))
    elif args.op == "wait-focus":
        print(json.dumps(wait_focus(
            args.pid, name=args.name, role=args.role,
            identity=args.identity, not_identity=args.not_identity, timeout=args.timeout
        )))
    elif args.op == "find":
        print(json.dumps(find_control(args.pid, args.name, args.role, args.timeout, expected_text=args.text)))
    elif args.op == "click":
        info = find_control(args.pid, args.name, args.role, args.timeout)
        b = info["bounds"]
        if not b or b["w"] <= 0 or b["h"] <= 0:
            raise SystemExit(f"No screen bounds for {args.name!r}: {info}")
        cx, cy = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
        subprocess.run(["xdotool", "mousemove", str(cx), str(cy), "click", "1"], check=True, timeout=5)
        print(json.dumps(info))
    elif args.op == "crop-control":
        info = find_control(args.pid, args.name, args.role, args.timeout)
        crop_region(info["bounds"], args.out, args.pad)
        print(json.dumps(info))
    elif args.op == "crop-focus":
        info = current_focus(args.pid, args.timeout)
        crop_region(info["bounds"], args.out, args.pad)
        print(json.dumps(info))


if __name__ == "__main__":
    main()
