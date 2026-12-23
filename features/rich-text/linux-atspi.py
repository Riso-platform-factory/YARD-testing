"""Collect real native children in source order for the linked-text sample."""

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
from checks import check_tree


Atspi.init()
pid, output = int(sys.argv[1]), Path(sys.argv[2])
rows = []


@skip_stale_node
def walk(node, parent=None):
    index = len(rows)
    rows.append(dict(id=index, parent=parent, role=node.get_role_name(), name=node.get_name() or '', value=''))
    # Value, when provided by an adapter, must not repeat the group's text.
    try:
        text = node.get_text_iface()
        if text:
            rows[-1]['text'] = read_atspi_text(node, Atspi)
    except Exception:
        pass
    for i in range(node.get_child_count()):
        child = node.get_child_at_index(i)
        if child:
            walk(child, index)


desktop = Atspi.get_desktop(0)
for i in range(desktop.get_child_count()):
    app = desktop.get_child_at_index(i)
    if app and app.get_process_id() == pid:
        walk(app)
output.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
check_tree(rows)
