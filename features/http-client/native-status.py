"""Save HTTP's native StatusLine text from the runner's AT-SPI bus."""

import sys as _atspi_sys
from pathlib import Path as _AtspiPath
_atspi_sys.path.insert(0, str(_AtspiPath(__file__).resolve().parents[2] / 'scripts'))
from atspi_walk import skip_stale_node
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text
import gi
gi.require_version('Atspi', '2.0')
from gi.repository import Atspi

Atspi.init()
pid, output = int(sys.argv[1]), Path(sys.argv[2])
values = []


@skip_stale_node
def walk(node):
    if node.get_role_name() == 'status bar':
        value = node.get_name() or read_atspi_text(node, Atspi)
        if value:
            values.append(value)
    for index in range(node.get_child_count()):
        child = node.get_child_at_index(index)
        if child:
            walk(child)


desktop = Atspi.get_desktop(0)
for index in range(desktop.get_child_count()):
    app = desktop.get_child_at_index(index)
    if app and app.get_process_id() == pid:
        walk(app)
output.write_text(json.dumps(values, ensure_ascii=False), encoding='utf-8')
