"""AT-SPI inspection, context menu queries, pointer actions, and field cropping for spellcheck (#78)."""

import argparse
import json
import re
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

LOADING_ITEM = "Loading spelling suggestions\u2026"


def iter_app_nodes(pid):
    Atspi.init()
    desktop = Atspi.get_desktop(0)
    if desktop is None:
        return
    for index in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(index)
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
    component = node.get_component_iface()
    if component is not None:
        ext = component.get_extents(Atspi.CoordType.SCREEN)
        bounds = {"x": ext.x, "y": ext.y, "w": ext.width, "h": ext.height}
    action_iface = node.get_action_iface()
    n_actions = 0
    if action_iface is not None:
        try:
            n_actions = action_iface.get_n_actions()
        except GLib.Error:
            n_actions = 0
    return {
        "role": role,
        "name": name,
        "focused": state.contains(Atspi.StateType.FOCUSED),
        "enabled": state.contains(Atspi.StateType.ENABLED),
        "sensitive": state.contains(Atspi.StateType.SENSITIVE),
        "n_actions": n_actions,
        "bounds": bounds,
    }


def parse_roles(raw):
    if not raw:
        return None
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def x11_window_box_by_id(wid):
    try:
        out = subprocess.check_output(
            ["xwininfo", "-id", str(wid)],
            encoding="utf-8",
            stderr=subprocess.DEVNULL,
            timeout=4,
        )
        vals = {}
        for line in out.splitlines():
            s = line.strip()
            if s.startswith("Absolute upper-left X:"):
                vals["x"] = int(s.split(":", 1)[1].strip())
            elif s.startswith("Absolute upper-left Y:"):
                vals["y"] = int(s.split(":", 1)[1].strip())
            elif s.startswith("Width:"):
                vals["w"] = int(s.split(":", 1)[1].strip())
            elif s.startswith("Height:"):
                vals["h"] = int(s.split(":", 1)[1].strip())
        if len(vals) == 4 and vals["w"] > 0 and vals["h"] > 0:
            return vals
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def window_box_for_pid(pid):
    for search_args in (
        ["xdotool", "search", "--onlyvisible", "--pid", str(pid)],
        ["xdotool", "search", "--pid", str(pid)],
    ):
        try:
            out = subprocess.check_output(
                search_args,
                encoding="utf-8",
                stderr=subprocess.DEVNULL,
                timeout=4,
            )
            wids = [line.strip() for line in out.splitlines() if line.strip().isdigit()]
            best = None
            for wid in wids:
                box = x11_window_box_by_id(wid)
                if box and box["w"] > 50 and box["h"] > 50:
                    if best is None or (box["w"] * box["h"]) > (best["w"] * best["h"]):
                        best = box
            if best is not None:
                return best
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def clamp_to_window(pid, x, y):
    wb = window_box_for_pid(pid)
    if wb is None:
        return int(x), int(y)
    cx = max(wb["x"] + 2, min(wb["x"] + wb["w"] - 3, int(x)))
    cy = max(wb["y"] + 2, min(wb["y"] + wb["h"] - 3, int(y)))
    return cx, cy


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


def find_node(pid, name=None, roles=None, not_role=None, timeout=8.0):
    deadline = time.monotonic() + timeout
    seen = set()
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                info = describe(node, path)
                if info["name"] or info["role"] in ("menu", "status bar", "entry", "text", "password text"):
                    seen.add((info["role"], info["name"]))
                if name is not None and info["name"] != name:
                    continue
                if roles is not None and info["role"] not in roles:
                    continue
                if not_role is not None and info["role"] == not_role:
                    continue
                return info, node
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(
        f"AT-SPI node name={name!r} roles={roles!r} not_role={not_role!r} not found; "
        f"seen={sorted(seen)[:50]}"
    )


def wait_status(pid, pattern, timeout=15.0):
    regex = re.compile(pattern)
    deadline = time.monotonic() + timeout
    observed = set()
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                role = node.get_role_name() or ""
                if role != "status bar":
                    continue
                name = node.get_name() or ""
                observed.add(name)
                if regex.fullmatch(name):
                    return describe(node, path)
            except GLib.Error:
                continue
        time.sleep(0.1)
    raise SystemExit(
        f"AT-SPI status bar matching {pattern!r} not found; observed status bars={sorted(observed)}"
    )


def wait_focus(pid, name=None, roles=None, timeout=6.0):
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
                if roles is not None and info["role"] not in roles:
                    continue
                return info
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(f"Timed out waiting for AT-SPI focus name={name!r} roles={roles!r}; last={last}")


def wait_spelling_menu(pid, timeout=8.0):
    deadline = time.monotonic() + timeout
    last_menus = []
    while time.monotonic() < deadline:
        menus = []
        for node, path in iter_app_nodes(pid):
            try:
                if (node.get_role_name() or "") != "menu":
                    continue
                menu_info = describe(node, path)
                items = []
                for idx in range(node.get_child_count()):
                    child = node.get_child_at_index(idx)
                    if child is not None:
                        items.append(describe(child, path + (idx,)))
                menus.append({"menu": menu_info, "items": items})
            except GLib.Error:
                continue
        last_menus = menus
        for entry in menus:
            names = [item["name"] for item in entry["items"] if item["name"]]
            if "Ignore" in names and "Learn in this app" in names and LOADING_ITEM not in names:
                return entry
        time.sleep(0.08)
    raise SystemExit(f"AT-SPI loaded spelling menu not found; observed menus={last_menus}")


def wait_menu_absent(pid, timeout=6.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = False
        any_nodes = False
        for node, _ in iter_app_nodes(pid):
            try:
                any_nodes = True
                if (node.get_role_name() or "") == "menu":
                    found = True
                    break
            except GLib.Error:
                continue
        if any_nodes and not found:
            return {"absent": "menu"}
        time.sleep(0.08)
    raise SystemExit("AT-SPI menu remained open")


def crop_bounds(b, out_path, inset=2, scale=100):
    x = b["x"] + inset
    y = b["y"] + inset
    w = max(1, b["w"] - 2 * inset)
    h = max(1, b["h"] - 2 * inset)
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
    return {"x": x, "y": y, "w": w, "h": h}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "op",
        choices=("wait-status", "find", "click", "wait-focus", "crop", "wait-spelling-menu", "menu-absent"),
    )
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--name")
    parser.add_argument("--role")
    parser.add_argument("--not-role")
    parser.add_argument("--pattern")
    parser.add_argument("--out")
    parser.add_argument("--inset", type=int, default=2)
    parser.add_argument("--scale", type=int, default=100)
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args()
    roles = parse_roles(args.role)

    if args.op == "wait-status":
        print(json.dumps(wait_status(args.pid, args.pattern, args.timeout)))
    elif args.op == "find":
        info, _ = find_node(args.pid, args.name, roles, args.not_role, args.timeout)
        print(json.dumps(info))
    elif args.op == "click":
        info, _ = find_node(args.pid, args.name, roles, args.not_role, args.timeout)
        b = info["bounds"]
        if not b or b["w"] <= 0 or b["h"] <= 0:
            raise SystemExit(f"No bounds for click on {info}")
        cx, cy = clamp_to_window(args.pid, b["x"] + b["w"] // 2, b["y"] + b["h"] // 2)
        subprocess.run(["xdotool", "mousemove", "--", str(cx), str(cy), "click", "1"], check=True, timeout=5)
        print(json.dumps({"node": info, "x": cx, "y": cy}))
    elif args.op == "wait-focus":
        print(json.dumps(wait_focus(args.pid, args.name, roles, args.timeout)))
    elif args.op == "crop":
        info, _ = find_node(args.pid, args.name, roles, args.not_role, args.timeout)
        b = info["bounds"]
        if not b or b["w"] <= 0 or b["h"] <= 0:
            raise SystemExit(f"No bounds for crop on {info}")
        rect = crop_bounds(b, args.out, inset=args.inset, scale=args.scale)
        print(json.dumps({"node": info, "crop": rect}))
    elif args.op == "wait-spelling-menu":
        print(json.dumps(wait_spelling_menu(args.pid, args.timeout)))
    elif args.op == "menu-absent":
        print(json.dumps(wait_menu_absent(args.pid, args.timeout)))


if __name__ == "__main__":
    main()
