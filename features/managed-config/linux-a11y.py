"""Read the real AT-SPI subtree or invoke a named settings section."""
import argparse
import json
from pathlib import Path
import time
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text

import gi
gi.require_version('Atspi', '2.0')
from gi.repository import Atspi


def snapshot(node):
    state = node.get_state_set()
    action = node.get_action_iface()
    text = read_atspi_text(node, Atspi)
    value = text if node.get_role_name() in ('entry', 'text') else ''
    return dict(name=node.get_name() or '', description=node.get_description() or '',
                text=text, value=value, role=node.get_role_name(),
                interfaces=list(node.get_interfaces()), attributes=node.get_attributes(),
                editable=state.contains(Atspi.StateType.EDITABLE),
                enabled=state.contains(Atspi.StateType.ENABLED),
                action=bool(action and action.get_n_actions()),
                children=[snapshot(node.get_child_at_index(i)) for i in range(node.get_child_count())
                          if node.get_child_at_index(i) is not None])


def descendants(node):
    yield node
    for i in range(node.get_child_count()):
        child = node.get_child_at_index(i)
        if child is not None:
            yield from descendants(child)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('pid', type=int)
    parser.add_argument('operation', choices=['snapshot', 'section'])
    parser.add_argument('argument')
    args = parser.parse_args()
    Atspi.init()
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        try:
            desktop = Atspi.get_desktop(0)
            apps = [desktop.get_child_at_index(i) for i in range(desktop.get_child_count())]
            apps = [app for app in apps if app.get_process_id() == args.pid]
            if len(apps) == 1:
                if args.operation == 'snapshot':
                    Path(args.argument).write_text(json.dumps(snapshot(apps[0])), encoding='utf-8')
                    return
                matches = [n for n in descendants(apps[0]) if n.get_name() == args.argument
                           and n.get_role() == Atspi.Role.LIST_ITEM]
                if len(matches) == 1:
                    action = matches[0].get_action_iface()
                    if action and action.get_n_actions() and action.do_action(0):
                        return
        except Exception:
            pass  # Adapter may be updating; absence never produces passing evidence.
        time.sleep(.2)
    raise SystemExit('Unable to observe/invoke the requested AT-SPI node')


if __name__ == '__main__':
    main()
