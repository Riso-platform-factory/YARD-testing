"""AT-SPI inspection, native role/value/state readback, and cropping for form-controls (#56)."""

import argparse
import json
import subprocess
import sys
import time
from checks import increment_action_index, target_visible, invoke_increment_button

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
    num_val = num_min = num_max = None
    val_iface = node.get_value_iface()
    if val_iface is not None:
        try:
            num_val = Atspi.Value.get_current_value(val_iface)
            num_min = Atspi.Value.get_minimum_value(val_iface)
            num_max = Atspi.Value.get_maximum_value(val_iface)
        except GLib.Error:
            pass
    text_val = None
    text_iface = node.get_text_iface()
    if text_iface is not None:
        try:
            text_val = Atspi.Text.get_text(text_iface, 0, -1)
        except GLib.Error:
            pass
    obj_path = getattr(node, "path", None) or "/".join(str(p) for p in path)
    return {
        "identity": f"{obj_path}@{'.'.join(str(p) for p in path)}",
        "role": role,
        "name": name,
        "description": desc,
        "focused": state.contains(Atspi.StateType.FOCUSED),
        "checked": state.contains(Atspi.StateType.CHECKED),
        "pressed": state.contains(Atspi.StateType.PRESSED),
        "indeterminate": state.contains(Atspi.StateType.INDETERMINATE),
        "selected": state.contains(Atspi.StateType.SELECTED),
        "enabled": state.contains(Atspi.StateType.ENABLED),
        "sensitive": state.contains(Atspi.StateType.SENSITIVE),
        "editable": state.contains(Atspi.StateType.EDITABLE),
        "read_only": state.contains(Atspi.StateType.READ_ONLY),
        "value": num_val,
        "min": num_min,
        "max": num_max,
        "text": text_val,
        "bounds": bounds,
    }


def find_node(pid, name, role=None, near_y=None, timeout=6.0, identity=None, parent_name=None):
    deadline = time.monotonic() + timeout
    seen = set()
    while time.monotonic() < deadline:
        matches = []
        for node, path in iter_app_nodes(pid):
            try:
                info = describe(node, path)
                if info["name"]:
                    seen.add((info["role"], info["name"]))
                if info["name"] != name or (role is not None and info["role"] != role):
                    continue
                if identity is not None and info["identity"] != identity:
                    continue
                if parent_name is not None:
                    parent = node.get_parent()
                    if parent is None or parent.get_name() != parent_name:
                        continue
                matches.append((info, node))
            except GLib.Error:
                continue
        if matches:
            if near_y is not None:
                matches.sort(key=lambda pair: abs(((pair[0]["bounds"] or {}).get("y", 0)) - near_y))
            return matches[0]
        time.sleep(0.1)
    raise SystemExit(f"AT-SPI node name={name!r} role={role!r} parent={parent_name!r} not found; seen={sorted(seen)[:50]}")


def wait_focus(pid, *, name=None, identity=None, timeout=5.0):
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
                if identity is not None and info["identity"] != identity:
                    continue
                return info
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(f"Timed out waiting for focus (name={name!r}, identity={identity!r}); last={last}")


def visible_node(pid, name, role=None, near_y=None, timeout=6.0):
    info, node = find_node(pid, name, role, near_y, timeout)
    identity = info["identity"]
    wid = subprocess.check_output(["xdotool", "search", "--onlyvisible", "--pid", str(pid)], text=True, timeout=4).splitlines()[0]
    for _ in range(24):
        geometry = dict(line.split("=", 1) for line in subprocess.check_output(
            ["xdotool", "getwindowgeometry", "--shell", wid], text=True, timeout=4).splitlines() if "=" in line)
        viewport = {k: int(geometry[v]) for k, v in (("x", "X"), ("y", "Y"), ("w", "WIDTH"), ("h", "HEIGHT"))}
        info, node = find_node(pid, name, role, timeout=timeout, identity=identity)
        if info["bounds"] and target_visible(info["bounds"], viewport):
            return info, node
        if not info["bounds"]:
            raise SystemExit("Target has no usable bounds")
        direction = "5" if info["bounds"]["y"] > viewport["y"] + viewport["h"] / 2 else "4"
        subprocess.run(["xdotool", "mousemove", str(viewport["x"] + min(300, viewport["w"] // 3)),
                        str(viewport["y"] + viewport["h"] // 2), "click", "--repeat", "2", "--delay", "40", direction], check=True, timeout=5)
        time.sleep(0.12)
    raise SystemExit("Target did not become fully visible inside YARD; refusing off-window input/crop")


def wait_value(pid, name, expected, tol=0.02, timeout=5.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        info, _ = find_node(pid, name, timeout=2.0)
        last = info
        if info["value"] is not None and abs(info["value"] - expected) <= tol:
            return info
        time.sleep(0.1)
    raise SystemExit(f"Timed out waiting for {name!r} value={expected} (+/-{tol}); last={last}")


def display_geometry():
    try:
        out = subprocess.check_output(["xdotool", "getdisplaygeometry"], encoding="utf-8", timeout=4).split()
        if len(out) >= 2:
            sw, sh = int(out[0]), int(out[1])
            if sw > 0 and sh > 0:
                return sw, sh
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def crop_bounds(b, out_path, scale=100, pad=6, extra_top=0, extra_bottom=0, below=0, ocr_prep=False):
    if below > 0:
        x = b["x"] - pad
        y = b["y"] + b["h"] + 2
        w = b["w"] + 2 * pad
        h = below
    else:
        x = b["x"] - pad
        y = b["y"] - pad - extra_top
        w = b["w"] + 2 * pad
        h = b["h"] + 2 * pad + extra_top + extra_bottom
    if x < 0:
        w += x
        x = 0
    if y < 0:
        h += y
        y = 0
    geom = display_geometry()
    if geom is not None:
        sw, sh = geom
        w = min(w, sw - x)
        h = min(h, sh - y)
    if w <= 0 or h <= 0:
        raise SystemExit(f"Invalid bounds for crop: {b} (clamped to {w}x{h}+{x}+{y})")
    cmd = ["import", "-window", "root", "-crop", f"{w}x{h}+{x}+{y}", "+repage"]
    if scale != 100:
        cmd += ["-resize", f"{scale}%"]
    cmd += ["-depth", "8", str(out_path)]
    subprocess.run(cmd, check=True, timeout=8)
    if ocr_prep:
        subprocess.run(
            [
                "convert",
                str(out_path),
                "-colorspace",
                "Gray",
                "-auto-level",
                "-bordercolor",
                "white",
                "-border",
                "20",
                "-depth",
                "8",
                f"PNG24:{out_path}",
            ],
            check=True,
            timeout=8,
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "op",
        choices=("find", "visible", "absent", "click", "click-right", "focus", "wait-focus", "wait-value", "crop", "crop-below", "step"),
    )
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--name")
    parser.add_argument("--role")
    parser.add_argument("--parent-name", help="Require this immediate parent for find")
    parser.add_argument("--near-y", type=int)
    parser.add_argument("--identity")
    parser.add_argument("--expected", type=float)
    parser.add_argument("--out")
    parser.add_argument("--scale", type=int, default=100)
    parser.add_argument("--pad", type=int, default=6)
    parser.add_argument("--extra-top", type=int, default=0)
    parser.add_argument("--extra-bottom", type=int, default=0)
    parser.add_argument("--below", type=int, default=34)
    parser.add_argument("--ocr-prep", action="store_true")
    parser.add_argument("--timeout", type=float, default=6.0)
    args = parser.parse_args()

    if args.op == "step":
        info, node = find_node(args.pid, args.name, args.role, args.near_y, args.timeout)
        action = node.get_action_iface()
        if action is not None:
            try:
                names = [action.get_action_name(i) for i in range(action.get_n_actions())]
            except GLib.Error:
                names = []
            index = increment_action_index(names)
            if index is not None:
                if not action.do_action(index):
                    raise SystemExit("AT-SPI Increment was refused")
                print("Invoked AT-SPI Increment")
                return
        # The pinned Unix adapter may expose only Value.SetCurrentValue on
        # the spin button. Use its native + action, not a computed SetValue.
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            _, button = find_node(args.pid, "Increment", "push button", info["bounds"]["y"], args.timeout)
            try:
                invoked = invoke_increment_button(button)
            except GLib.Error:
                invoked = False
            if invoked:
                print("Invoked AT-SPI Increment button action")
                return
            time.sleep(0.1)
        raise SystemExit("AT-SPI Increment button action unavailable or refused after redraw wait")
    elif args.op == "find":
        info, _ = find_node(args.pid, args.name, args.role, args.near_y, args.timeout, parent_name=args.parent_name)
        print(json.dumps(info))
    elif args.op == "visible":
        info, _ = visible_node(args.pid, args.name, args.role, args.near_y, args.timeout)
        print(json.dumps(info))
    elif args.op == "absent":
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            found = False
            any_nodes = False
            for node, path in iter_app_nodes(args.pid):
                try:
                    any_nodes = True
                    if (node.get_name() or "") == args.name:
                        found = True
                        break
                except GLib.Error:
                    continue
            if any_nodes and not found:
                print(json.dumps({"absent": args.name}))
                return
            time.sleep(0.1)
        raise SystemExit(f"AT-SPI node {args.name!r} remained present.")
    elif args.op == "click":
        info, _ = visible_node(args.pid, args.name, args.role, args.near_y, args.timeout)
        b = info["bounds"]
        cx, cy = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
        subprocess.run(["xdotool", "mousemove", str(cx), str(cy), "click", "1"], check=True, timeout=5)
        print(json.dumps(info))
    elif args.op == "click-right":
        # Click the drawn label beside a switch/checkbox (starts ~42px from left of the switch row).
        info, _ = visible_node(args.pid, args.name, args.role, args.near_y, args.timeout)
        b = info["bounds"]
        offset = min(72, b["w"] - 12) if b["w"] > 90 else max(b["w"] * 3 // 4, b["w"] - 12)
        cx, cy = b["x"] + offset, b["y"] + b["h"] // 2
        subprocess.run(["xdotool", "mousemove", str(cx), str(cy), "click", "1"], check=True, timeout=5)
        print(json.dumps(info))
    elif args.op == "focus":
        print(json.dumps(wait_focus(args.pid, timeout=args.timeout)))
    elif args.op == "wait-focus":
        print(json.dumps(wait_focus(args.pid, name=args.name, identity=args.identity, timeout=args.timeout)))
    elif args.op == "wait-value":
        print(json.dumps(wait_value(args.pid, args.name, args.expected, timeout=args.timeout)))
    elif args.op == "crop":
        info, _ = visible_node(args.pid, args.name, args.role, args.near_y, args.timeout)
        crop_bounds(
            info["bounds"], args.out, scale=args.scale, pad=args.pad,
            extra_top=args.extra_top, extra_bottom=args.extra_bottom, ocr_prep=args.ocr_prep,
        )
        print(json.dumps(info))
    elif args.op == "crop-below":
        info, _ = visible_node(args.pid, args.name, args.role, args.near_y, args.timeout)
        crop_bounds(info["bounds"], args.out, scale=args.scale, pad=args.pad, below=args.below)
        print(json.dumps(info))


if __name__ == "__main__":
    main()
