"""Read real AT-SPI nodes, scoped to the application PID."""
import json
from pathlib import Path
import sys
import time

import gi
gi.require_version('Atspi', '2.0')
from gi.repository import Atspi
from checks import check


def snapshot(node, rows):
    state = node.get_state_set()
    text = node.get_text_iface()
    rows.append(dict(name=node.get_name() or '', role=node.get_role_name(),
                     focused=state.contains(Atspi.StateType.FOCUSED),
                     placeholder=node.get_attributes().get('placeholder-text', ''),
                     value=Atspi.Text.get_text(text, 0, -1) if text else ''))
    for i in range(node.get_child_count()):
        child = node.get_child_at_index(i)
        if child is not None:
            snapshot(child, rows)


def main():
    pid, phase, output, *args = sys.argv[1:]
    Atspi.init()
    deadline = time.monotonic() + 10
    error = 'Application absent from AT-SPI'
    while time.monotonic() < deadline:
        rows = []
        try:
            desktop = Atspi.get_desktop(0)
            for i in range(desktop.get_child_count()):
                app = desktop.get_child_at_index(i)
                if app is not None and app.get_process_id() == int(pid):
                    snapshot(app, rows)
            Path(output).write_text(json.dumps(rows, indent=2) + '\n')
            check(rows, phase, *args)
            print('Observed Settings page:', phase)
            return
        except Exception as caught:
            error = str(caught)
        time.sleep(.2)
    raise SystemExit(error)


if __name__ == '__main__':
    main()
