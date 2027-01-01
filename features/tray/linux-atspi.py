"""Dump visible AT-SPI nodes for the tray tour window as JSON."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from atspi_text import read_atspi_text

try:
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib
except ImportError as error:
    print(f"AT-SPI runner dependency unavailable: {error}", file=sys.stderr)
    raise SystemExit(77) from None


def dump_app_nodes(pid):
    Atspi.init()
    desktop = Atspi.get_desktop(0)
    if desktop is None:
        return []
    nodes = []
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is None:
            continue
        try:
            if app.get_process_id() != pid:
                continue
        except GLib.Error:
            continue
        stack = [app]
        while stack:
            node = stack.pop()
            try:
                role = node.get_role_name() or ""
                name = node.get_name() or ""
                text = ""
                if node.get_text_iface() is not None:
                    text = read_atspi_text(node, Atspi)
                state = node.get_state_set()
                showing = state.contains(Atspi.StateType.SHOWING)
                bounds = None
                comp = node.get_component_iface()
                if comp is not None:
                    ext = comp.get_extents(Atspi.CoordType.SCREEN)
                    bounds = {
                        "x": int(ext.x),
                        "y": int(ext.y),
                        "w": int(ext.width),
                        "h": int(ext.height),
                    }
                nodes.append({
                    "role": role,
                    "name": name,
                    "text": text,
                    "showing": bool(showing),
                    "bounds": bounds,
                })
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
    return nodes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    payload = json.dumps(dump_app_nodes(args.pid), ensure_ascii=False)
    if args.output is not None:
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)


if __name__ == "__main__":
    main()
