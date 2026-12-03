"""AT-SPI inspection, menu bar queries, pointer helpers, and cropping for app-menu-bar (#58)."""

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


def parse_attr_int(attrs, key):
    val = attrs.get(key)
    if val is None:
        return None
    s = str(val).strip()
    return int(s) if s.isdigit() else s


def describe(node, path, origin=None):
    role = node.get_role_name() or ""
    name = node.get_name() or ""
    state = node.get_state_set()
    bounds = None
    comp = node.get_component_iface()
    if comp is not None:
        # GPUI on Linux X11 (ddb90e5) never calls a11y_update_window_bounds(), so
        # accesskit_unix leaves root_window_bounds at (0, 0) and CoordType.SCREEN returns
        # window-relative coords. Read CoordType.WINDOW and add the X11 window origin.
        coord_type = Atspi.CoordType.WINDOW if origin is not None else Atspi.CoordType.SCREEN
        ext = comp.get_extents(coord_type)
        if origin is not None and ext.width > 0 and ext.height > 0:
            bounds = {
                "x": ext.x + origin[0],
                "y": ext.y + origin[1],
                "w": ext.width,
                "h": ext.height,
            }
        else:
            bounds = {"x": ext.x, "y": ext.y, "w": ext.width, "h": ext.height}
    action_iface = node.get_action_iface()
    n_actions = 0
    if action_iface is not None:
        try:
            n_actions = action_iface.get_n_actions()
        except GLib.Error:
            n_actions = 0
    attrs = {}
    try:
        attrs = node.get_attributes() or {}
    except GLib.Error:
        attrs = {}
    obj_path = getattr(node, "path", None) or "/".join(str(p) for p in path)
    return {
        "identity": f"{obj_path}@{'.'.join(str(p) for p in path)}",
        "role": role,
        "name": name,
        "focused": state.contains(Atspi.StateType.FOCUSED),
        "checked": state.contains(Atspi.StateType.CHECKED),
        "checkable": state.contains(Atspi.StateType.CHECKABLE),
        "enabled": state.contains(Atspi.StateType.ENABLED),
        "sensitive": state.contains(Atspi.StateType.SENSITIVE),
        "n_actions": n_actions,
        "posinset": parse_attr_int(attrs, "posinset"),
        "setsize": parse_attr_int(attrs, "setsize"),
        "bounds": bounds,
    }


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
    try:
        out = subprocess.check_output(
            ["xdotool", "getwindowgeometry", "--shell", str(wid)],
            encoding="utf-8",
            stderr=subprocess.DEVNULL,
            timeout=4,
        )
        vals = {}
        for line in out.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                if k in ("X", "Y", "WIDTH", "HEIGHT"):
                    vals[k] = int(v.strip())
        if len(vals) == 4 and vals["WIDTH"] > 0 and vals["HEIGHT"] > 0:
            return {"x": vals["X"], "y": vals["Y"], "w": vals["WIDTH"], "h": vals["HEIGHT"]}
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def x11_window_ids_for_pid(pid):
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
            if wids:
                good = []
                for wid in wids:
                    box = x11_window_box_by_id(wid)
                    if box and box["w"] > 50 and box["h"] > 50:
                        good.append((wid, box))
                if good:
                    return good
        except (OSError, subprocess.SubprocessError):
            continue
    return []


def window_box_for_pid(pid, wid=None):
    if wid is not None:
        box = x11_window_box_by_id(wid)
        if box is not None:
            return box
    good = x11_window_ids_for_pid(pid)
    if good:
        return max(good, key=lambda pair: pair[1]["w"] * pair[1]["h"])[1]
    for node, path in iter_app_nodes(pid):
        try:
            role = node.get_role_name() or ""
            if role in ("frame", "window"):
                info = describe(node, path)
                b = info["bounds"]
                if b and b["w"] > 50 and b["h"] > 50:
                    return b
        except GLib.Error:
            continue
    return None


def clamp_to_box(wb, x, y):
    if wb is None:
        return int(x), int(y)
    cx = max(wb["x"] + 2, min(wb["x"] + wb["w"] - 3, int(x)))
    cy = max(wb["y"] + 2, min(wb["y"] + wb["h"] - 3, int(y)))
    return cx, cy


def find_node(pid, name=None, role=None, roles=None, timeout=6.0, origin=None):
    deadline = time.monotonic() + timeout
    seen = set()
    role_set = set(roles) if roles else ({role} if role is not None else None)
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                info = describe(node, path, origin=origin)
                if info["name"] or info["role"] in ("menu", "menu bar", "dialog", "entry", "text"):
                    seen.add((info["role"], info["name"]))
                if name is not None and info["name"] != name:
                    continue
                if role_set is not None and info["role"] not in role_set:
                    continue
                return info, node
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(
        f"AT-SPI node name={name!r} role={role or roles!r} not found; seen={sorted(seen)[:50]}"
    )


def find_menubar(pid, expected_name=None, expected_count=None, timeout=6.0, origin=None):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                if (node.get_role_name() or "") != "menu bar":
                    continue
                info = describe(node, path, origin=origin)
                items = []
                for idx in range(node.get_child_count()):
                    child = node.get_child_at_index(idx)
                    if child is not None:
                        items.append(describe(child, path + (idx,), origin=origin))
                info["items"] = items
                last = info
                if expected_name is not None and info["name"] != expected_name:
                    continue
                if expected_count is not None and len(items) != expected_count:
                    continue
                return info
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(
        f"AT-SPI menu bar (name={expected_name!r}, count={expected_count!r}) not found; last={last}"
    )


def find_menu(pid, contains_item=None, timeout=6.0, origin=None):
    deadline = time.monotonic() + timeout
    last_menus = []
    while time.monotonic() < deadline:
        menus = []
        for node, path in iter_app_nodes(pid):
            try:
                if (node.get_role_name() or "") != "menu":
                    continue
                m_info = describe(node, path, origin=origin)
                items = []
                for idx in range(node.get_child_count()):
                    child = node.get_child_at_index(idx)
                    if child is not None:
                        items.append(describe(child, path + (idx,), origin=origin))
                m_info["items"] = items
                menus.append(m_info)
            except GLib.Error:
                continue
        last_menus = menus
        for m in menus:
            if contains_item is None or any(it["name"] == contains_item for it in m["items"]):
                return m
        time.sleep(0.08)
    raise SystemExit(f"AT-SPI menu (contains={contains_item!r}) not found; saw {len(last_menus)}: {last_menus}")


def wait_menu_absent(pid, contains_item=None, timeout=6.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = False
        any_nodes = False
        for node, path in iter_app_nodes(pid):
            try:
                any_nodes = True
                if (node.get_role_name() or "") != "menu":
                    continue
                if contains_item is None:
                    found = True
                    break
                for idx in range(node.get_child_count()):
                    child = node.get_child_at_index(idx)
                    if child is not None and (child.get_name() or "") == contains_item:
                        found = True
                        break
                if found:
                    break
            except GLib.Error:
                continue
        if any_nodes and not found:
            return {"absent": contains_item or "menu"}
        time.sleep(0.08)
    raise SystemExit(f"AT-SPI menu (contains={contains_item!r}) remained open.")


def wait_focus(pid, *, name=None, role=None, identity=None, timeout=5.0, origin=None):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                if not node.get_state_set().contains(Atspi.StateType.FOCUSED):
                    continue
                info = describe(node, path, origin=origin)
                last = info
                if name is not None and info["name"] != name:
                    continue
                if role is not None and info["role"] != role:
                    continue
                if identity is not None and info["identity"] != identity:
                    continue
                return info
            except GLib.Error:
                continue
        time.sleep(0.07)
    raise SystemExit(
        f"Timed out waiting for focus (name={name!r}, role={role!r}, identity={identity!r}); last={last}"
    )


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


def crop_bounds(b, out_path, scale=200, pad=4, inset=0, below=0, ocr_prep=False):
    if below > 0:
        x = b["x"] - pad
        y = b["y"] + b["h"] + 2
        w = b["w"] + 2 * pad
        h = below
    elif inset > 0:
        x = b["x"] + inset
        y = b["y"] + inset
        w = max(1, b["w"] - 2 * inset)
        h = max(1, b["h"] - 2 * inset)
    else:
        x = b["x"] - pad
        y = b["y"] - pad
        w = b["w"] + 2 * pad
        h = b["h"] + 2 * pad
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
        choices=(
            "find",
            "find-text",
            "find-all",
            "absent",
            "find-menubar",
            "find-menu",
            "menu-absent",
            "focus",
            "wait-focus",
            "click",
            "right-click",
            "hover",
            "invoke",
            "window-box",
            "window-ids",
            "crop",
        ),
    )
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--wid")
    parser.add_argument("--name")
    parser.add_argument("--role")
    parser.add_argument("--identity")
    parser.add_argument("--contains")
    parser.add_argument("--count", type=int)
    parser.add_argument("--out")
    parser.add_argument("--scale", type=int, default=200)
    parser.add_argument("--pad", type=int, default=4)
    parser.add_argument("--inset", type=int, default=0)
    parser.add_argument("--below", type=int, default=0)
    parser.add_argument("--ocr-prep", action="store_true")
    parser.add_argument("--timeout", type=float, default=6.0)
    args = parser.parse_args()

    wb = None
    origin = None
    if args.op not in ("window-box", "window-ids", "absent", "menu-absent"):
        wb = window_box_for_pid(args.pid, args.wid)
        if wb is not None:
            origin = (wb["x"], wb["y"])

    if args.op == "find":
        info, _ = find_node(args.pid, args.name, args.role, timeout=args.timeout, origin=origin)
        print(json.dumps(info))
    elif args.op == "find-text":
        info, _ = find_node(args.pid, args.name, roles=("entry", "text"), timeout=args.timeout, origin=origin)
        print(json.dumps(info))
    elif args.op == "find-all":
        found = []
        for node, path in iter_app_nodes(args.pid):
            try:
                info = describe(node, path, origin=origin)
                if args.name is not None and info["name"] != args.name:
                    continue
                if args.role is not None and info["role"] != args.role:
                    continue
                found.append(info)
            except GLib.Error:
                continue
        print(json.dumps(found))
    elif args.op == "absent":
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            found = False
            any_nodes = False
            for node, path in iter_app_nodes(args.pid):
                try:
                    any_nodes = True
                    n = node.get_name() or ""
                    r = node.get_role_name() or ""
                    if (args.name is None or n == args.name) and (args.role is None or r == args.role):
                        found = True
                        break
                except GLib.Error:
                    continue
            if any_nodes and not found:
                print(json.dumps({"absent": args.name, "role": args.role}))
                return
            time.sleep(0.08)
        raise SystemExit(f"AT-SPI node name={args.name!r} role={args.role!r} remained present.")
    elif args.op == "find-menubar":
        print(json.dumps(find_menubar(args.pid, args.name, args.count, args.timeout, origin=origin)))
    elif args.op == "find-menu":
        print(json.dumps(find_menu(args.pid, args.contains, args.timeout, origin=origin)))
    elif args.op == "menu-absent":
        print(json.dumps(wait_menu_absent(args.pid, args.contains, args.timeout)))
    elif args.op == "focus":
        print(json.dumps(wait_focus(args.pid, timeout=args.timeout, origin=origin)))
    elif args.op == "wait-focus":
        print(
            json.dumps(
                wait_focus(
                    args.pid,
                    name=args.name,
                    role=args.role,
                    identity=args.identity,
                    timeout=args.timeout,
                    origin=origin,
                )
            )
        )
    elif args.op in ("click", "right-click", "hover"):
        info, _ = find_node(args.pid, args.name, args.role, timeout=args.timeout, origin=origin)
        b = info["bounds"]
        if not b or b["w"] <= 0 or b["h"] <= 0:
            raise SystemExit(f"No bounds for {args.op} on {info}")
        cx, cy = clamp_to_box(wb, b["x"] + b["w"] // 2, b["y"] + b["h"] // 2)
        cmd = ["xdotool", "mousemove", str(cx), str(cy)]
        if args.op == "click":
            cmd += ["click", "1"]
        elif args.op == "right-click":
            cmd += ["click", "3"]
        subprocess.run(cmd, check=True, timeout=5)
        print(json.dumps({"node": info, "x": cx, "y": cy}))
    elif args.op == "invoke":
        info, node = find_node(args.pid, args.name, args.role, timeout=args.timeout, origin=origin)
        action_iface = node.get_action_iface()
        if action_iface is None or action_iface.get_n_actions() == 0:
            raise SystemExit(f"AT-SPI node {info} exposes no actions to invoke.")
        if not action_iface.do_action(0):
            raise SystemExit(f"AT-SPI do_action(0) returned false on {info}")
        print(json.dumps({"invoked": info}))
    elif args.op == "window-box":
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            wb = window_box_for_pid(args.pid, args.wid)
            if wb is not None:
                print(json.dumps(wb))
                return
            time.sleep(0.1)
        raise SystemExit(f"Could not find X11 or AT-SPI window box for pid {args.pid}")
    elif args.op == "window-ids":
        good = x11_window_ids_for_pid(args.pid)
        print(json.dumps([{"id": wid, "bounds": box} for wid, box in good]))
    elif args.op == "crop":
        if args.name is None and args.role in ("entry", "text"):
            info, _ = find_node(args.pid, None, roles=("entry", "text"), timeout=args.timeout, origin=origin)
        else:
            info, _ = find_node(args.pid, args.name, args.role, timeout=args.timeout, origin=origin)
        crop_bounds(
            info["bounds"],
            args.out,
            scale=args.scale,
            pad=args.pad,
            inset=args.inset,
            below=args.below,
            ocr_prep=args.ocr_prep,
        )
        print(json.dumps(info))


if __name__ == "__main__":
    main()
