"""Read the current localized palette through AT-SPI, then crop its surface."""

import sys as _atspi_sys
from pathlib import Path as _AtspiPath
_atspi_sys.path.insert(0, str(_AtspiPath(__file__).resolve().parents[2] / 'scripts'))
from atspi_walk import skip_stale_node
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text
from checks import palette_search
import gi
gi.require_version('Atspi', '2.0')
from gi.repository import Atspi, GLib


def observe(pid):
    rows = []

    @skip_stale_node
    def walk(node, parent=None):
        index = len(rows)
        role = node.get_role_name()
        row = dict(id=index, parent=parent, role=role, name=node.get_name() or '')
        row['selected'] = node.get_state_set().contains(Atspi.StateType.SELECTED)
        if row['name'] == 'Lệnh' and role in ('entry', 'text'):
            row['text'] = read_atspi_text(node, Atspi)
        if role == 'dialog' and row['name'] == 'Bảng lệnh':
            rect = node.get_component_iface().get_extents(Atspi.CoordType.SCREEN)
            row['bounds'] = [rect.x, rect.y, rect.width, rect.height]
        rows.append(row)
        for i in range(node.get_child_count()):
            child = node.get_child_at_index(i)
            if child:
                walk(child, index)

    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app and app.get_process_id() == pid:
            walk(app)
    return rows


if __name__ == '__main__':
    Atspi.init()
    pid, query, output = int(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    deadline = time.monotonic() + 8
    while True:
        rows = observe(pid)
        output.with_suffix('.json').write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
        try:
            dialog = palette_search('linux', rows, query)
            break
        except AssertionError:
            # The input and results are published on the next frame. Keep
            # the last tree, but emit a failure only if it never settles.
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.15)
    x, y, width, height = dialog['bounds']
    assert x >= 0 and y >= 0 and width > 0 and height > 0, 'Invalid palette crop bounds.'
    subprocess.run(['import', '-window', 'root', '-crop', f'{width}x{height}+{x}+{y}',
                    '+repage', str(output.with_suffix('.png'))], check=True, timeout=8)
