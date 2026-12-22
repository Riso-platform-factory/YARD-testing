"""Linked static text must be exposed once through ordered native children."""
import json
from pathlib import Path
import sys

SAMPLES = (
    (("link", "Open website"), ("label", " or "), ("link", "Open email"), ("label", ".")),
    (("link", "JavaScript"), ("label", ", "), ("link", "Local file"),
     ("label", ", or "), ("link", "URL with credentials"), ("label", ".")),
)


def check_tree(rows):
    for sample in SAMPLES:
        first = [n for n in rows if n['role'] in ('link', 'ControlType.Hyperlink') and n['name'] == sample[0][1]]
        assert len(first) == 1, 'Missing or duplicate sample link'
        parent = next(n for n in rows if n['id'] == first[0]['parent'])
        assert parent['role'] in ('grouping', 'group', 'panel', 'ControlType.Group'), 'Linked text is not a group'
        assert not parent.get('name') and not parent.get('value') and not parent.get('text'), 'Group duplicates visible text'
        children = [n for n in rows if n.get('parent') == parent['id']]
        actual = []
        for child in children:
            if child['role'] in ('link', 'ControlType.Hyperlink'):
                kind = 'link'
            else:
                assert child['role'] in ('label', 'static', 'ControlType.Text'), 'Unexpected linked-text child role'
                kind = 'label'
            actual.append((kind, child['name']))
        assert tuple(actual) == sample, 'Missing, reordered or duplicated visible text'


if __name__ == '__main__':
    check_tree(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')))
