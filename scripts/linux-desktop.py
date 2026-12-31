"""Speak to GTK/GPUI through AT-SPI and interpret captured notification traffic."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from atspi_text import read_atspi_text

def nodes(root):
    yield root
    for index in range(root.get_child_count()):
        child = root.get_child_at_index(index)
        if child is not None:
            yield from nodes(child)


def pointer_action(action, box):
    x, y = box.x + box.width // 2, box.y + box.height // 2
    if action in ('drag_inside', 'drag_past'):
        # Start on the first line. Hold beyond the frame for the bounded case.
        start = (box.x + 12, box.y + box.height // 6)
        end = (x, box.y + box.height + 32 if action == 'drag_past' else box.y + box.height * 5 // 6)
        subprocess.run(['xdotool', 'mousemove', *map(str, start), 'mousedown', '1'], check=True, timeout=5)
        try:
            moves = []
            for step in range(1, 13):
                point = [str(a + (b - a) * step // 12) for a, b in zip(start, end)]
                moves.extend(['mousemove', *point, 'sleep', '0.04'])
            subprocess.run(['xdotool', *moves, 'sleep', '0.3'], check=True, timeout=5)
        finally:
            subprocess.run(['xdotool', 'mouseup', '1'], check=True, timeout=5)
        return
    repeat, button = {'edit': (1, 1), 'double_click': (2, 1),
                      'wheel_up': (5, 4), 'wheel_down': (12, 5)}[action]
    subprocess.run(['xdotool', 'mousemove', str(x), str(y), 'click', '--repeat', str(repeat),
                    '--delay', '60', str(button)], check=True, timeout=5)


def find(args):
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib

    Atspi.init()
    deadline = time.monotonic() + args.timeout
    names = set()
    while time.monotonic() < deadline:
        for app in nodes_at_desktop(Atspi):
            try:
                if args.pid is not None and app.get_process_id() != args.pid:
                    continue
                roots = [app]
                if args.window:
                    roots = [app.get_child_at_index(i) for i in range(app.get_child_count())]
                    roots = [node for node in roots if node and node.get_name() == args.window]
                if args.prompt_contains:
                    if not roots:
                        continue
                    prompts = []
                    for prompt in nodes(app):
                        if prompt.get_role() not in (Atspi.Role.DIALOG, Atspi.Role.ALERT):
                            continue
                        for label in nodes(prompt):
                            if label.get_role() not in (Atspi.Role.LABEL, Atspi.Role.STATIC):
                                continue
                            name = label.get_name() or ""
                            text = label.get_text_iface()
                            if text is not None:
                                name += " " + read_atspi_text(label, Atspi)
                            if args.prompt_contains in name and "already exists" in name:
                                print(f"GTK confirmation: {name.strip()}")
                                prompts.append(prompt)
                                break
                    roots = prompts
                if args.operation == "absent":
                    tree_names = {node.get_name() for root in roots for node in nodes(root)}
                    if any(tree_names) and args.name not in tree_names:
                        print(f"AT-SPI no longer exposes {args.name!r}")
                        return
                    continue
                for root in roots:
                    for node in nodes(root):
                        name, role = node.get_name(), node.get_role()
                        if name:
                            names.add(name)
                        if args.operation == "current-focus":
                            if node.get_state_set().contains(Atspi.StateType.FOCUSED):
                                print(json.dumps([node.get_role_name(), name or ""]))
                                return
                            continue
                        if args.operation == "entry":
                            if role in (Atspi.Role.ENTRY, Atspi.Role.TEXT):
                                text = node.get_text_iface()
                                if text is not None and read_atspi_text(node, Atspi) == args.name:
                                    if args.set_text is not None:
                                        edit = node.get_editable_text_iface()
                                        if edit is None or not Atspi.EditableText.set_text_contents(edit, args.set_text):
                                            continue
                                    return
                            continue
                        if name != args.name or (args.role and node.get_role_name() != args.role):
                            continue
                        if args.operation == "name":
                            if args.placeholder is None or node.get_attributes().get("placeholder-text") == args.placeholder:
                                print(f"AT-SPI exposed {name!r}" +
                                      (f" with placeholder {args.placeholder!r}" if args.placeholder else ""))
                                return
                            continue
                        if args.operation == "focused":
                            if node.get_state_set().contains(Atspi.StateType.FOCUSED):
                                print(f"AT-SPI focus returned to {name!r}")
                                return
                            continue
                        if args.operation == "invoke":
                            if role not in (Atspi.Role.PUSH_BUTTON, Atspi.Role.TOGGLE_BUTTON):
                                continue
                            action = node.get_action_iface()
                            if action is not None and action.do_action(0):
                                return
                        if args.operation in ("select", "edit", "double_click", "wheel_up",
                                              "wheel_down", "drag_inside", "drag_past"):
                            if args.operation in ("edit", "wheel_down", "drag_inside", "drag_past") and role not in (
                                    Atspi.Role.ENTRY, Atspi.Role.TEXT):
                                continue  # Section headings have the same names as the fields.
                            component = node.get_component_iface()
                            if component is None:
                                continue
                            box = component.get_extents(Atspi.CoordType.SCREEN)
                            if box.width <= 0 or box.height <= 0 or box.x < 0 or box.y < 0:
                                continue
                            if args.operation != "select":
                                pointer_action(args.operation, box)
                                return
                            command = ["xdotool", "mousemove", str(box.x + box.width // 2),
                                       str(box.y + box.height // 2)]
                            if args.extend:
                                command += ["keydown", "Control_L"]
                            if args.press_only:
                                command += ["mousedown", "1", "sleep", "0.15"]
                            else:
                                command += ["click", "1"]
                            if args.extend:
                                command += ["keyup", "Control_L"]
                            subprocess.run(command, check=True, timeout=5)
                            return
            except GLib.Error:
                continue
        time.sleep(0.15)
    raise SystemExit(f"AT-SPI {args.operation} {args.name!r} in {args.window or args.pid}: "
                     f"observed accessible names {sorted(names)[:60]}")


def nodes_at_desktop(Atspi):
    desktop = Atspi.get_desktop(0)
    if desktop:
        for index in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(index)
            if app is not None:
                yield app


def messages(path):
    headers = re.compile(r"^(?:signal|method call|method return|error) time=")
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if headers.match(line):
            rows.append((number, line, []))
        elif rows:
            rows[-1][2].append(line.strip())
    return rows


def notification(args):
    path = Path(args.log)
    deadline = time.monotonic() + args.timeout
    while True:
        rows = messages(path)
        calls = [(number, header, payload) for number, header, payload in rows
                 if "interface=org.freedesktop.Notifications; member=Notify" in header]
        if args.kind == "absent":
            unwanted = [(n, h) for n, h, _ in rows
                        if "interface=org.freedesktop.Notifications; member=" + args.title in h]
            if unwanted:
                raise SystemExit(f"{path.name}: unexpected {args.title} at {unwanted}")
            print(f"{path.name}: no {args.title} through line "
                  f"{rows[-1][0] if rows else 0}")
            return
        if args.kind == "action":
            for number, header, payload in rows:
                if ("interface=org.freedesktop.Notifications; member=ActionInvoked" in header
                        and payload[:2] == ["uint32 " + args.title, "string " + json.dumps(args.body)]):
                    print(f"{path.name} line {number}: ActionInvoked({args.title}, {args.body})")
                    return
        elif args.kind == "expired":
            for number, header, payload in rows:
                if ("interface=org.freedesktop.Notifications; member=NotificationClosed" in header
                        and payload[:2] == ["uint32 " + args.title, "uint32 1"]):
                    print(f"{path.name} line {number}: notification {args.title} expired (reason 1)")
                    return
        else:
            for number, header, payload in reversed(calls):
                required = ["string " + json.dumps(s) for s in args.require]
                if (len(payload) < 5 or payload[:2] != ['string "yard"', "uint32 0"]
                        or payload[3:5] != ["string " + json.dumps(args.title),
                                            "string " + json.dumps(args.body)]
                        or not all(s in payload[5:] for s in required)):
                    continue
                sender = re.search(r"sender=(\S+)", header)[1]
                serial = int(re.search(r"\bserial=(\d+)", header)[1])
                for reply_number, reply, data in rows:
                    if (reply.startswith("method return ") and f"destination={sender} " in reply
                            and f"reply_serial={serial}" == reply.split()[-1]
                            and data and re.fullmatch(r"uint32 [1-9]\d*", data[0])):
                        print(f"{path.name} lines {number}/{reply_number}: Notify from yard, "
                              f"{args.title!r} / {args.body!r}, replaces_id=0", file=sys.stderr)
                        print(data[0].split()[1])
                        return
        if time.monotonic() >= deadline:
            observed = [(n, payload[:12]) for n, _, payload in calls]
            raise SystemExit(f"{path.name}: expected {args.kind} {args.title!r} {args.body!r}; "
                             f"observed Notify calls {observed}")
        time.sleep(0.15)


parser = argparse.ArgumentParser()
commands = parser.add_subparsers(dest="command", required=True)
a11y = commands.add_parser("a11y")
a11y.add_argument("operation", choices=("name", "absent", "focused", "current-focus", "invoke", "select", "entry",
                                        "edit", "double_click", "wheel_up", "wheel_down", "drag_inside", "drag_past"))
a11y.add_argument("name")
a11y.add_argument("--pid", type=int)
a11y.add_argument("--placeholder")
a11y.add_argument("--role")
a11y.add_argument("--window")
a11y.add_argument("--timeout", type=float, default=8)
a11y.add_argument("--extend", action="store_true")
a11y.add_argument("--press-only", action="store_true")
a11y.add_argument("--set-text")
a11y.add_argument("--prompt-contains")
dbus = commands.add_parser("dbus")
dbus.add_argument("log")
dbus.add_argument("kind", choices=("post", "action", "absent", "expired"))
dbus.add_argument("title")
dbus.add_argument("body", nargs="?")
dbus.add_argument("--require", action="append", default=[])
dbus.add_argument("--timeout", type=float, default=10)
if __name__ == "__main__":
    options = parser.parse_args()
    if options.command == "a11y":
        find(options)
    else:
        notification(options)
