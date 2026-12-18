"""Judge normalized native observations of the Settings page."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text, display_text



def check(rows, phase, search="Search settings", value=None):
    fields = [r for r in rows if r['name'] == search and r['role'] in
              ('entry', 'text', 'ControlType.Edit')]
    if phase == 'closed':
        assert not fields, 'Settings search remains after closing its tab'
        assert any(r['name'] == 'Name' and r['focused'] for r in rows), 'Previous Name focus was not restored'
        return
    assert len(fields) == 1, 'Expected one Settings search input'
    assert any(r['name'] in ('Settings', 'Cài đặt') and r['role'] in
               ('panel', 'pane', 'ControlType.Pane') for r in rows), 'Settings is not a page pane'
    assert not any(r['role'] == 'dialog' for r in rows), 'Settings opened a dialog'
    assert fields[0]['focused'], 'Settings search is not focused'
    if phase == 'open':
        breadcrumb = 'Settings › General' if search == 'Search settings' else 'Cài đặt › Chung'
        assert any(display_text(r) == breadcrumb for r in rows), 'Missing General page breadcrumb'
        assert fields[0]['value'] == '', 'Initial Settings search is not empty'
        if fields[0]['role'] in ('entry', 'text'):
            assert fields[0].get('placeholder') == search, 'Settings search placeholder metadata is absent'
    if value is not None:
        assert fields[0]['value'] == value, 'Search input did not receive typing'
    names = [display_text(r) for r in rows]
    if phase == 'filtered':
        assert 'General › Language' in names, 'Matching field lacks page/subgroup heading'
        assert any(r['name'] == 'Locale' for r in rows), 'Matching field absent'
        assert not any(r['name'] == 'Proxy' for r in rows), 'Unmatched field remains'
    if phase == 'empty':
        assert 'No settings match' in names, 'Empty search message absent'
        assert not any(r['name'] in ('Locale', 'Proxy') for r in rows), 'Fields remain in empty search'


if __name__ == '__main__':
    check(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')), *sys.argv[2:])
