"""Checks for tree-view edit tour cases (#183)."""

import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from logs import diagnostic_paths, iter_lifecycle_lines

TREE_NAME = "Editable projects"
LOADED_ROWS = ["Projects", "Design", "Engineering", "Research", "Shared"]
FIVE_EDIT_ROWS = [
    *LOADED_ROWS,
    "Project 14",
    "Project 15",
    "Project 16",
    "Project 17",
    "Project 18",
]
RENAMED_ROW = "Renamed project 19"
RENAMED_ROWS = [
    "Projects",
    "Design",
    RENAMED_ROW,
    "Research",
    "Shared",
    "Project 14",
    "Project 15",
    "Project 16",
    "Project 17",
    "Project 18",
]
MOVED_ROWS = [
    "Projects",
    RENAMED_ROW,
    "Design",
    "Research",
    "Shared",
    "Project 14",
    "Project 15",
    "Project 16",
    "Project 17",
    "Project 18",
]
REMOVED_ROWS = [
    "Projects",
    "Design",
    "Research",
    "Shared",
    "Project 14",
    "Project 15",
    "Project 16",
    "Project 17",
    "Project 18",
]
PRIVATE_NODE_NAMES = [*FIVE_EDIT_ROWS, RENAMED_ROW]

EXPECTED_ROWS = {
    "loaded": LOADED_ROWS,
    "five-edits": FIVE_EDIT_ROWS,
    "renamed": RENAMED_ROWS,
    "moved": MOVED_ROWS,
    "removed": REMOVED_ROWS,
    "refreshed": REMOVED_ROWS,
}


def load_trace(home):
    rows = []
    for raw in iter_lifecycle_lines(Path(home) / "logs"):
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def is_selected(row):
    desc = (row.get("description") or "").lower()
    if re.search(r"\bunselected\b", desc):
        return False
    return row.get("selected") is True or bool(re.search(r"\bselected\b", desc))


def check_rows(rows, stage, selected_name=None):
    expected = EXPECTED_ROWS[stage]
    names = [r.get("name") for r in rows]
    if names != expected:
        raise ValueError(f"{stage}: expected rows {expected}, observed {names}")
    if any("loading" in (name or "").lower() for name in names):
        raise ValueError(f"{stage}: unexpected loading row in {names}")
    if selected_name is not None:
        matches = [r for r in rows if r.get("name") == selected_name]
        if len(matches) != 1 or not is_selected(matches[0]):
            raise ValueError(f"{stage}: expected row {selected_name!r} to be selected, observed {matches}")
    return f"{stage}: verified {len(names)} row(s): {names}" + (
        f" (selected={selected_name!r})" if selected_name is not None else ""
    )


def check_selected(rows, name):
    matches = [r for r in rows if r.get("name") == name]
    if len(matches) != 1 or not is_selected(matches[0]):
        raise ValueError(f"Expected row {name!r} to be selected, observed {matches}")
    return f"Verified row {name!r} is selected."


def check_tree_edit_trace(records, after, expected_edits):
    groups = [
        r for idx, r in enumerate(records, 1)
        if idx > after and r.get("kind") == "group-start" and r.get("name") == "tree-edit"
    ]
    if len(groups) != 1:
        raise ValueError(f"Expected 1 tree-edit group after record {after}, found {len(groups)}: {groups}")
    group = groups[0]
    fields = dict(group.get("fields", {}))
    for idx, r in enumerate(records, 1):
        if (
            idx > after
            and r.get("kind") == "line"
            and r.get("group") == group.get("id")
            and r.get("message") == "fields recorded"
        ):
            fields.update(r.get("fields", {}))
    actual_edits = fields.get("edits")
    if actual_edits != expected_edits:
        raise ValueError(f"Expected tree-edit edits={expected_edits}, found {fields}")
    applied = [
        r for idx, r in enumerate(records, 1)
        if idx > after
        and r.get("kind") == "line"
        and r.get("group") == group.get("id")
        and r.get("level") == "DEBUG"
        and r.get("message") == "tree edits applied"
    ]
    if not applied:
        raise ValueError(f"Expected DEBUG 'tree edits applied' inside tree-edit group {group.get('id')}")
    return f"Verified 1 tree-edit group with edits={actual_edits}."


def check_refresh_trace(records, after):
    groups = [
        r for idx, r in enumerate(records, 1)
        if idx > after and r.get("kind") == "group-start" and r.get("name") == "tree-set-roots"
    ]
    if len(groups) != 1:
        raise ValueError(f"Expected 1 tree-set-roots group after record {after}, found {len(groups)}: {groups}")
    roots = groups[0].get("fields", {}).get("roots")
    if roots != 1:
        raise ValueError(f"Expected tree-set-roots roots=1, found {groups[0].get('fields')}")
    return "Verified 1 tree-set-roots group with roots=1."


def check_privacy(home):
    logs = Path(home) / "logs"
    leaks = []
    for path in [*diagnostic_paths(logs), logs / "lifecycle.old.jsonl", logs / "lifecycle.jsonl"]:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        for name in PRIVATE_NODE_NAMES:
            if name in text:
                leaks.append(f"{path.name} leaked {name!r}")
    if leaks:
        raise ValueError("Tree privacy check failed: " + "; ".join(leaks))
    return f"Verified none of {len(PRIVATE_NODE_NAMES)} node name(s) appeared in yard.log or lifecycle.jsonl."


def main():
    cmd = sys.argv[1]
    try:
        if cmd == "rows":
            rows = json.loads(sys.argv[2])
            stage = sys.argv[3]
            selected = sys.argv[4] if len(sys.argv) > 4 else None
            print(check_rows(rows, stage, selected))
        elif cmd == "rows-file":
            rows = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8-sig"))
            stage = sys.argv[3]
            selected = sys.argv[4] if len(sys.argv) > 4 else None
            print(check_rows(rows, stage, selected))
        elif cmd == "selected":
            print(check_selected(json.loads(sys.argv[2]), sys.argv[3]))
        elif cmd == "selected-file":
            rows = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8-sig"))
            print(check_selected(rows, sys.argv[3]))
        elif cmd == "trace-count":
            print(len(load_trace(sys.argv[2])))
        elif cmd == "trace-edit":
            print(check_tree_edit_trace(load_trace(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])))
        elif cmd == "trace-refresh":
            print(check_refresh_trace(load_trace(sys.argv[2]), int(sys.argv[3])))
        elif cmd == "privacy":
            print(check_privacy(sys.argv[2]))
        else:
            raise ValueError(f"Unknown command {cmd!r}")
    except ValueError as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
