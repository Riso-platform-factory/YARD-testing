"""AT-SPI snapshot and X11 window-box helper for ui-design-rules (#80)."""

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


def describe(node, origin=None):
    role = node.get_role_name() or ""
    name = node.get_name() or ""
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
    return {"role": role, "name": name, "bounds": bounds}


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


def window_box_for_pid(pid, wid=None):
    if wid is not None:
        b = x11_window_box_by_id(wid)
        if b is not None:
            return b
    for search_args in (
        ["xdotool", "search", "--onlyvisible", "--pid", str(pid)],
        ["xdotool", "search", "--pid", str(pid)],
    ):
        try:
            out = subprocess.check_output(search_args, encoding="utf-8", stderr=subprocess.DEVNULL, timeout=4)
            wids = [line.strip() for line in out.splitlines() if line.strip().isdigit()]
            best = None
            for cand in wids:
                box = x11_window_box_by_id(cand)
                if box and box["w"] > 50 and box["h"] > 50:
                    if best is None or (box["w"] * box["h"]) > (best["w"] * best["h"]):
                        best = box
            if best:
                return best
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def snapshot(pid, wid, expect_heading=None, timeout=8.0):
    deadline = time.monotonic() + timeout
    last_nodes = []
    while time.monotonic() < deadline:
        win = window_box_for_pid(pid, wid)
        if win is None:
            time.sleep(0.1)
            continue
        origin = (win["x"], win["y"])
        nodes = []
        for node, _ in iter_app_nodes(pid):
            try:
                info = describe(node, origin=origin)
                b = info["bounds"]
                if not b or b["w"] <= 0 or b["h"] <= 0:
                    continue
                nodes.append(info)
            except GLib.Error:
                continue
        last_nodes = nodes
        if expect_heading is None or any(
            n["role"] == "heading" and n["name"] == expect_heading for n in nodes
        ):
            # Determine title bar bottom from menu bar or caption buttons near top of window.
            top_chrome = [
                n["bounds"]["y"] + n["bounds"]["h"]
                for n in nodes
                if n["role"] in ("menu bar", "menu item")
                and n["bounds"]["y"] < win["y"] + 60
            ]
            tb_bottom = max(top_chrome) if top_chrome else (win["y"] + 34)
            # S47: page tours mount the Tours Activity Bar left of the body; record its
            # right edge as body_left and exclude chrome inside the Activity Bar from card controls.
            activity_bars = [
                n["bounds"]
                for n in nodes
                if n["role"] == "tool bar" and n["name"] == "Activity Bar"
            ]
            body_left = max((b["x"] + b["w"] for b in activity_bars), default=win["x"])
            # Filter content-region nodes strictly below the title bar and visible inside window.
            headings, fields, controls = [], [], []
            for n in nodes:
                b = n["bounds"]
                if b["y"] < tb_bottom - 2:
                    continue
                if b["y"] >= win["y"] + win["h"] - 2:
                    continue
                if activity_bars and b["x"] + b["w"] <= body_left + 2:
                    continue
                if n["role"] == "tool bar" and n["name"] == "Activity Bar":
                    continue
                if n["role"] in (
                    "frame",
                    "window",
                    "application",
                    "panel",
                    "filler",
                    "scroll pane",
                    "grouping",
                    "section",
                    "landmark",
                ):
                    continue
                item = {"name": n["name"], "role": n["role"], **b}
                if n["role"] == "heading":
                    headings.append(item)
                elif n["role"] in ("entry", "text", "password text"):
                    fields.append(item)
                    controls.append(item)
                else:
                    controls.append(item)
            # Headline is a heading too. Wait for it above the expected first
            # section so a partial tree cannot promote a section to the title.
            headings.sort(key=lambda hd: hd["y"])
            if expect_heading and not any(hd["name"] == expect_heading for hd in headings[1:]):
                time.sleep(0.1)
                continue
            return {
                "window": win,
                "title_bar_bottom": tb_bottom,
                "body_left": body_left,
                "headings": headings,
                "fields": fields,
                "controls": controls,
            }
        time.sleep(0.1)
    raise SystemExit(
        f"Timed out waiting for AT-SPI heading={expect_heading!r}; saw {len(last_nodes)} nodes: "
        f"{[(n['role'], n['name']) for n in last_nodes[:30]]}"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("op", choices=("snapshot", "window-box"))
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--wid")
    parser.add_argument("--expect-heading")
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args()

    if args.op == "window-box":
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            wb = window_box_for_pid(args.pid, args.wid)
            if wb is not None:
                print(json.dumps(wb))
                return
            time.sleep(0.1)
        raise SystemExit(f"Could not find window box for pid {args.pid}")
    elif args.op == "snapshot":
        print(json.dumps(snapshot(args.pid, args.wid, args.expect_heading, args.timeout)))


if __name__ == "__main__":
    main()
