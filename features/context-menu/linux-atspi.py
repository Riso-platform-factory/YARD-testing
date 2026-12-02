"""AT-SPI inspection, menu/popover queries, pointer helpers, and cropping for context-menu (#57)."""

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
    action_iface = node.get_action_iface()
    n_actions = 0
    if action_iface is not None:
        try:
            n_actions = action_iface.get_n_actions()
        except GLib.Error:
            n_actions = 0
    text_iface = node.get_text_iface()
    has_editable = node.get_editable_text_iface() is not None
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
        "has_text_iface": text_iface is not None,
        "has_editable_text_iface": has_editable,
        "bounds": bounds,
    }


def x11_window_box_by_id(wid):
    # Prefer xwininfo: it reports root-relative Absolute upper-left X/Y plus Width/Height
    # directly via XTranslateCoordinates without xdotool's reparenting offset quirk.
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


def x11_window_box_for_pid(pid):
    wids = []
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
                break
        except (OSError, subprocess.SubprocessError):
            continue
    best = None
    for wid in wids:
        box = x11_window_box_by_id(wid)
        if box and box["w"] > 50 and box["h"] > 50:
            if best is None or (box["w"] * box["h"]) > (best["w"] * best["h"]):
                best = box
    return best


def window_box_for_pid(pid):
    x11_box = x11_window_box_for_pid(pid)
    if x11_box is not None:
        return x11_box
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


def clamp_to_window(pid, x, y):
    return clamp_to_box(window_box_for_pid(pid), x, y)


def find_node(pid, name=None, role=None, timeout=6.0):
    deadline = time.monotonic() + timeout
    seen = set()
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                info = describe(node, path)
                if info["name"] or info["role"] in ("menu", "dialog"):
                    seen.add((info["role"], info["name"]))
                if name is not None and info["name"] != name:
                    continue
                if role is not None and info["role"] != role:
                    continue
                return info, node
            except GLib.Error:
                continue
        time.sleep(0.08)
    raise SystemExit(f"AT-SPI node name={name!r} role={role!r} not found; seen={sorted(seen)[:50]}")


def find_menu(pid, contains_item=None, timeout=6.0):
    deadline = time.monotonic() + timeout
    last_menus = []
    while time.monotonic() < deadline:
        menus = []
        for node, path in iter_app_nodes(pid):
            try:
                if (node.get_role_name() or "") != "menu":
                    continue
                m_info = describe(node, path)
                items = []
                for idx in range(node.get_child_count()):
                    child = node.get_child_at_index(idx)
                    if child is not None:
                        items.append(describe(child, path + (idx,)))
                valid = [it["bounds"] for it in items if it["bounds"] and it["bounds"]["w"] > 0 and it["bounds"]["h"] > 0]
                if valid:
                    lx = min(b["x"] for b in valid)
                    ty = min(b["y"] for b in valid)
                    rx = max(b["x"] + b["w"] for b in valid)
                    by = max(b["y"] + b["h"] for b in valid)
                    m_info["items_bounds"] = {"x": lx, "y": ty, "w": rx - lx, "h": by - ty}
                else:
                    m_info["items_bounds"] = m_info["bounds"]
                m_info["items"] = items
                menus.append(m_info)
            except GLib.Error:
                continue
        last_menus = menus
        for m in menus:
            if contains_item is None or any(it["name"] == contains_item for it in m["items"]):
                return m
        time.sleep(0.08)
    raise SystemExit(f"AT-SPI menu (contains={contains_item!r}) not found; saw {len(last_menus)} menu(s): {last_menus}")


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
            "absent",
            "find-menu",
            "menu-absent",
            "focus",
            "wait-focus",
            "click",
            "right-click",
            "hover",
            "move-seq",
            "window-box",
            "crop",
            "audit-text-a11y",
        ),
    )
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--name")
    parser.add_argument("--role")
    parser.add_argument("--identity")
    parser.add_argument("--contains")
    parser.add_argument("--points")
    parser.add_argument("--step-ms", type=int, default=25)
    parser.add_argument("--out")
    parser.add_argument("--scale", type=int, default=200)
    parser.add_argument("--pad", type=int, default=4)
    parser.add_argument("--inset", type=int, default=0)
    parser.add_argument("--below", type=int, default=0)
    parser.add_argument("--ocr-prep", action="store_true")
    parser.add_argument("--timeout", type=float, default=6.0)
    args = parser.parse_args()

    if args.op == "find":
        info, _ = find_node(args.pid, args.name, args.role, args.timeout)
        print(json.dumps(info))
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
    elif args.op == "find-menu":
        print(json.dumps(find_menu(args.pid, args.contains, args.timeout)))
    elif args.op == "menu-absent":
        print(json.dumps(wait_menu_absent(args.pid, args.contains, args.timeout)))
    elif args.op == "focus":
        print(json.dumps(wait_focus(args.pid, timeout=args.timeout)))
    elif args.op == "wait-focus":
        print(
            json.dumps(
                wait_focus(
                    args.pid,
                    name=args.name,
                    role=args.role,
                    identity=args.identity,
                    timeout=args.timeout,
                )
            )
        )
    elif args.op in ("click", "right-click", "hover"):
        info, _ = find_node(args.pid, args.name, args.role, args.timeout)
        b = info["bounds"]
        if not b or b["w"] <= 0 or b["h"] <= 0:
            raise SystemExit(f"No bounds for {args.op} on {info}")
        cx, cy = clamp_to_window(args.pid, b["x"] + b["w"] // 2, b["y"] + b["h"] // 2)
        cmd = ["xdotool", "mousemove", "--", str(cx), str(cy)]
        if args.op == "click":
            cmd += ["click", "1"]
        elif args.op == "right-click":
            cmd += ["click", "3"]
        subprocess.run(cmd, check=True, timeout=5)
        print(json.dumps({"node": info, "x": cx, "y": cy}))
    elif args.op == "move-seq":
        pts = json.loads(args.points)
        wb = window_box_for_pid(args.pid)
        for px, py in pts:
            cx, cy = clamp_to_box(wb, px, py)
            subprocess.run(["xdotool", "mousemove", "--", str(cx), str(cy)], check=True, timeout=5)
            time.sleep(args.step_ms / 1000.0)
        print(json.dumps({"moved": len(pts)}))
    elif args.op == "window-box":
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            wb = window_box_for_pid(args.pid)
            if wb is not None:
                print(json.dumps(wb))
                return
            time.sleep(0.1)
        raise SystemExit(f"Could not find X11 or AT-SPI window box for pid {args.pid}")
    elif args.op == "crop":
        info, _ = find_node(args.pid, args.name, args.role, args.timeout)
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
    elif args.op == "audit-text-a11y":
        info, _ = find_node(args.pid, args.name, args.role, args.timeout)
        if not info["has_editable_text_iface"]:
            print(
                f"Known issue YARD#25: AT-SPI {args.name!r} ({info['role']}) exposes no EditableText interface "
                f"(has_text_iface={info['has_text_iface']}); verifying text value via cropped OCR."
            )
        else:
            print(f"AT-SPI {args.name!r} ({info['role']}) exposes EditableText.")
        print(json.dumps(info))


if __name__ == "__main__":
    main()
