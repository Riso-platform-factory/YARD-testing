"""Invoke an accessible content button below its identically named caption."""
import argparse
import time


def nodes(root):
    yield root
    for i in range(root.get_child_count()):
        child = root.get_child_at_index(i)
        if child is not None:
            yield from nodes(child)


def content_button(candidates):
    if len(candidates) != 2:
        return None
    candidates = sorted(candidates, key=lambda item: item[0])
    return candidates[1][1] if candidates[1][0] > candidates[0][0] else None


def invoke(pid, name):
    import gi
    gi.require_version('Atspi', '2.0')
    from gi.repository import Atspi, GLib
    Atspi.init()
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        try:
            desktop = Atspi.get_desktop(0)
            candidates = []
            for i in range(desktop.get_child_count()):
                app = desktop.get_child_at_index(i)
                if app.get_process_id() != pid:
                    continue
                for node in nodes(app):
                    if node.get_name() == name and node.get_role() == Atspi.Role.PUSH_BUTTON:
                        component = node.get_component_iface()
                        if component is None:
                            continue
                        box = component.get_extents(Atspi.CoordType.WINDOW)
                        if box.width > 0 and box.height > 0:
                            candidates.append((box.y, node))
            button = content_button(candidates)
            if button:
                action = button.get_action_iface()
                if action and action.get_n_actions() > 0 and action.do_action(0):
                    print('Invoked content button below native caption:', name)
                    return
        except GLib.Error:
            pass  # The application may be publishing a new accessibility tree.
        time.sleep(.1)
    raise SystemExit('Expected two distinct accessible buttons and an enabled content action: ' + name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('pid', type=int)
    parser.add_argument('name')
    args = parser.parse_args()
    invoke(args.pid, args.name)
