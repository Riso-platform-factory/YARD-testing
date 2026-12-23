"""Read real AT-SPI nodes, scoped to the application PID."""

import sys as _atspi_sys
from pathlib import Path as _AtspiPath
_atspi_sys.path.insert(0, str(_AtspiPath(__file__).resolve().parents[2] / 'scripts'))
from atspi_walk import skip_stale_node
import json
from pathlib import Path
import sys
import time
import traceback
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text, display_text


import gi
gi.require_version('Atspi', '2.0')
from gi.repository import Atspi, GLib
from checks import check


class ObservationPending(Exception):
    pass


@skip_stale_node
def snapshot(node, rows):
    if node is None:
        raise ObservationPending('AT-SPI node unavailable while waiting for Settings search')
    state = node.get_state_set()
    if state is None:
        raise ObservationPending('AT-SPI state unavailable while waiting for Settings search')
    content = read_atspi_text(node, Atspi)
    rows.append(dict(name=node.get_name() or '', role=node.get_role_name(),
                     focused=state.contains(Atspi.StateType.FOCUSED),
                     placeholder=(node.get_attributes() or {}).get('placeholder-text', ''),
                     text=content, value=content if node.get_role_name() in ('entry','text') else ''))
    for i in range(node.get_child_count()):
        child = node.get_child_at_index(i)
        if child is not None:
            snapshot(child, rows)


def observe(pid, phase, output, args=(), seconds=10):
    Atspi.init()
    deadline = time.monotonic() + seconds
    error = 'Application absent from AT-SPI while waiting for Settings search'
    while time.monotonic() < deadline:
        rows = []
        try:
            desktop = Atspi.get_desktop(0)
            if desktop is None:
                raise ObservationPending('AT-SPI desktop unavailable while waiting for Settings search')
            for i in range(desktop.get_child_count()):
                app = desktop.get_child_at_index(i)
                if app is not None and app.get_process_id() == int(pid):
                    snapshot(app, rows)
            Path(output).write_text(json.dumps(rows, indent=2) + '\n')
            check(rows, phase, *args)
            print('Observed Settings page:', phase)
            return
        except (AssertionError, ObservationPending, GLib.Error) as caught:
            error = str(caught)
        except Exception as caught:
            traceback.print_exc()
            raise SystemExit(f'Unexpected error observing Settings {phase}: {caught}') from None
        time.sleep(.2)
    raise SystemExit(f'Timed out after {seconds}s observing Settings {phase}: {error}')


def main():
    pid, phase, output, *args = sys.argv[1:]
    observe(pid, phase, output, args)


if __name__ == '__main__':
    main()
