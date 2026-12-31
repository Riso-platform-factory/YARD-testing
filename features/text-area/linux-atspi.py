"""AT-SPI inspection, cropping, and interaction helper for text-area (#55)."""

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
    text_val = None
    text_iface = node.get_text_iface()
    if text_iface is not None:
        try:
            text_val = Atspi.Text.get_text(text_iface, 0, -1)
        except GLib.Error:
            pass
    has_editable = node.get_editable_text_iface() is not None
    obj_path = getattr(node, "path", None) or "/".join(str(p) for p in path)
    return {
        "identity": f"{obj_path}@{'.'.join(str(p) for p in path)}",
        "role": role,
        "name": name,
        "focused": state.contains(Atspi.StateType.FOCUSED),
        "editable": state.contains(Atspi.StateType.EDITABLE),
        "read_only": state.contains(Atspi.StateType.READ_ONLY),
        "has_text_iface": text_iface is not None,
        "has_editable_text_iface": has_editable,
        "text": text_val,
        "bounds": bounds,
    }


def find_node(pid, name, role=None, timeout=6.0, require_bounds=False):
    # The section headings have the same names and precede the fields.
    roles = (role,) if role else (('entry', 'text') if name in ('Notes', 'Read-only sample') else ())
    deadline = time.monotonic() + timeout
    seen = set()
    while time.monotonic() < deadline:
        for node, path in iter_app_nodes(pid):
            try:
                info = describe(node, path)
                if info["name"]:
                    seen.add((info["role"], info["name"]))
                if info["name"] == name and (not roles or info["role"] in roles):
                    if require_bounds and not valid_bounds(info.get('bounds')):
                        continue
                    return info, node
            except GLib.Error:
                continue
        time.sleep(0.1)
    detail = ' with usable visible bounds' if require_bounds else ''
    raise SystemExit(f"Timed out waiting for AT-SPI node name={name!r} role={role!r}{detail}; seen={sorted(seen)[:40]}")


def valid_bounds(bounds):
    return (isinstance(bounds, dict) and all(isinstance(bounds.get(key), (int, float))
            for key in ('x', 'y', 'w', 'h')) and bounds['w'] > 0 and bounds['h'] > 0)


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


def crop_bounds(b, out_path, scale=200, pad=4, extra_bottom=0, inset=0, below=0, ocr_prep=False):
    if not valid_bounds(b):
        raise SystemExit('AT-SPI field has no usable bounds for the requested crop')
    if below > 0:
        x = b["x"] - pad
        y = b["y"] + b["h"] + 2
        w = b["w"] + 2 * pad
        h = below
    elif inset > 0:
        x = b["x"] + inset
        y = b["y"] + inset
        w = max(1, b["w"] - 2 * inset)
        h = max(1, b["h"] - 2 * inset + extra_bottom)
    else:
        x = b["x"] - pad
        y = b["y"] - pad
        w = b["w"] + 2 * pad
        h = b["h"] + 2 * pad + extra_bottom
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
    parser.add_argument("op", choices=("find", "absent", "click", "crop", "audit-a11y"))
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--name")
    parser.add_argument("--role")
    parser.add_argument("--out")
    parser.add_argument("--scale", type=int, default=200)
    parser.add_argument("--extra-bottom", type=int, default=0)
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
        info, _ = find_node(args.pid, args.name, args.role, args.timeout)
        b = info["bounds"]
        if not b or b["w"] <= 0 or b["h"] <= 0:
            raise SystemExit(f"No bounds for click on {info}")
        cx, cy = b["x"] + b["w"] // 2, b["y"] + b["h"] // 2
        subprocess.run(["xdotool", "mousemove", str(cx), str(cy), "click", "1"], check=True, timeout=5)
        print(json.dumps(info))
    elif args.op == "crop":
        info, _ = find_node(args.pid, args.name, args.role, args.timeout, require_bounds=True)
        crop_bounds(
            info["bounds"],
            args.out,
            scale=args.scale,
            extra_bottom=args.extra_bottom,
            inset=args.inset,
            below=args.below,
            ocr_prep=args.ocr_prep,
        )
        print(json.dumps(info))
    elif args.op == "audit-a11y":
        info, _ = find_node(args.pid, args.name, args.role, args.timeout)
        if not info["has_editable_text_iface"]:
            print(
                f"Known issue YARD#25: AT-SPI {args.name!r} ({info['role']}) exposes no EditableText interface "
                f"(has_text_iface={info['has_text_iface']}); verifying rendered text via cropped OCR."
            )
        else:
            print(f"AT-SPI {args.name!r} ({info['role']}) exposes EditableText.")
        print(json.dumps(info))


if __name__ == "__main__":
    main()
