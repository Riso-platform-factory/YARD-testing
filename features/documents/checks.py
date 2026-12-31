"""Checks for documents watch-folder cycle and unsaved draft crash recovery."""
import json
from pathlib import Path
import re
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import diagnostic_paths, iter_lifecycle_lines, lifecycle_paths

SENTINEL = "yard-draft-runner-check"
DRAFT_KEY = "draft.note"
DRAFT_TITLE = "Draft note"
START_RE = re.compile(r"^\S+\s+INFO\s+\[yard_log::diagnostic_log\]\s+yard\b.*\bstarting$")
LOG_LINE_RE = re.compile(r"^\S+\s+(\w+)\s+\[[^]]+\]\s+(.*)$")
UNCLEAN_WARN = "the previous run did not end cleanly"
CLEAN_CHECK_SUBSTR = "did not end cleanly"


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def load_trace(home):
    logs = Path(home) / "logs"
    require(bool(lifecycle_paths(logs)), f"Missing lifecycle trace under {logs}")
    rows = []
    for raw in iter_lifecycle_lines(logs):
        if not raw.strip():
            continue
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            break  # Live writer may still be completing its final record.
    return rows


def diagnostic_runs(home):
    logs = Path(home) / "logs"
    paths = diagnostic_paths(logs)
    require(bool(paths), f"Missing diagnostic log under {logs}")
    runs = []
    for path in paths:
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            if START_RE.match(line) or not runs:
                runs.append([])
            runs[-1].append(line)
    return runs


def group_fields(rows, group_name):
    groups = {}
    for row in rows:
        if row.get("kind") == "group-start" and row.get("name") == group_name:
            groups[row["id"]] = dict(row.get("fields", {}))
        elif row.get("kind") == "line" and row.get("group") in groups:
            if row.get("message") == "fields recorded":
                groups[row["group"]].update(row.get("fields", {}))
    return list(groups.values())


def check_no_draft_leaks(home, sentinel=SENTINEL):
    logs = Path(home) / "logs"
    forbidden = (sentinel, DRAFT_KEY, DRAFT_TITLE)
    for path in [*diagnostic_paths(logs), *lifecycle_paths(logs)]:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        for secret in forbidden:
            require(secret not in text, f"Draft privacy leak: {secret!r} found in {path.name}")


def check_no_watch_leaks(home):
    logs = Path(home) / "logs"
    for path in [*diagnostic_paths(logs), *lifecycle_paths(logs)]:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        for secret in ("document-watch-samples", "watched.note", "renamed.note"):
            require(secret not in text, f"Watch path leak: {secret!r} found in {path.name}")


def check_drafts_phase(phase, home, sentinel=SENTINEL):
    rows = load_trace(home)
    check_no_draft_leaks(home, sentinel)
    if phase == "after-a":
        writes = group_fields(rows, "document-draft-write")
        require(bool(writes), "Missing document-draft-write group after editing draft.")
        require(
            any(isinstance(f.get("bytes"), int) and f["bytes"] >= len(sentinel.encode("utf-8")) for f in writes),
            f"Expected document-draft-write bytes >= {len(sentinel.encode('utf-8'))}, saw {writes!r}.",
        )
        return "Verified document-draft-write and log privacy after launch A."

    if phase == "after-b-start":
        recovers = group_fields(rows, "document-drafts-recover")
        require(
            any(f.get("extension") == "documents_tour" and f.get("count") == 1 for f in recovers),
            f"Expected document-drafts-recover count=1 for documents_tour, saw {recovers!r}.",
        )
        runs = diagnostic_runs(home)
        require(len(runs) >= 2 and bool(START_RE.match(runs[-1][0])),
                f"Expected launch B diagnostic run after aborted launch A, found {len(runs)} run(s).")
        warns = [
            m[2] for line in runs[-1]
            if (m := LOG_LINE_RE.match(line)) and m[1] == "WARN" and UNCLEAN_WARN in m[2]
        ]
        require(len(warns) == 1, f"Expected 1 unclean-exit WARN in launch B, saw {warns!r}.")
        return "Verified draft recovery (count=1) and launch B unclean-exit WARN."

    if phase == "after-b-discard":
        groups = {r["id"]: r for r in rows if r.get("kind") == "group-start" and r.get("name") == "document-draft-delete"}
        require(bool(groups), "Missing document-draft-delete group after Discard.")
        deleted = [
            r for r in rows
            if r.get("kind") == "line" and r.get("group") in groups
            and r.get("message") == "draft deleted" and r.get("fields", {}).get("count") == 1
        ]
        require(bool(deleted), "Missing 'draft deleted' debug event with count=1.")
        return "Verified document-draft-delete after Discard."

    if phase == "after-c":
        recovers = group_fields(rows, "document-drafts-recover")
        require(
            any(f.get("extension") == "documents_tour" and f.get("count") == 0 for f in recovers),
            f"Expected document-drafts-recover count=0 for documents_tour on launch C, saw {recovers!r}.",
        )
        runs = diagnostic_runs(home)
        require(len(runs) >= 2 and bool(START_RE.match(runs[-1][0])),
                f"Expected launch C diagnostic run after launch B, found {len(runs)} run(s).")
        warns = [
            m[2] for line in runs[-1]
            if (m := LOG_LINE_RE.match(line)) and m[1] == "WARN" and CLEAN_CHECK_SUBSTR in m[2]
        ]
        require(not warns, f"Unexpected unclean-exit WARN in launch C: {warns!r}.")
        return "Verified launch C recovered 0 drafts and had no unclean-exit WARN."

    raise SystemExit(f"Unknown drafts check phase: {phase!r}")


def check_watch_folder(home):
    rows = load_trace(home)
    check_no_watch_leaks(home)
    groups = {r["id"]: r for r in rows if r.get("kind") == "group-start" and r.get("name") == "file-watch"}
    require(bool(groups), "Missing file-watch group.")
    events = [
        r for r in rows
        if r.get("kind") == "line" and r.get("group") in groups
    ]
    def has_field(key, value):
        return any(str(e.get("fields", {}).get(key)) == str(value) for e in events)
    require(has_field("folder_removed", 1) or has_field("changed", 1) or has_field("rescan", 1),
            "Missing expected file-watch batch event counts.")
    require(has_field("changed", 1), "Missing changed=1 file-watch event after Change.")
    return "Verified file-watch folder cycle trace and path privacy."


def main():
    op, *args = sys.argv[1:]
    if op == "drafts-check":
        phase, home = args[0], args[1]
        sentinel = args[2] if len(args) > 2 else SENTINEL
        print(check_drafts_phase(phase, home, sentinel))
    elif op == "watch-folder-check":
        print(check_watch_folder(args[0]))
    else:
        raise SystemExit(f"Unknown operation: {op}")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as error:
        raise SystemExit(str(error)) from None
