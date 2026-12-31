"""Native Settings evidence, byte-for-byte fixtures and completed-run checks."""
import json
from pathlib import Path
import re
import runpy
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from atspi_text import display_text

SEED = b"not json\nRunner-private-broken-186"
RUNTIME = b'{\n  "a": ?\n}'
VALID = b'{"runner": "Runner-private-fixed-186"}\n'
TITLE = "settings.json has an error"
BACKUP = "The current file is kept as a backup beside it."
REFUSED = "the settings file could not be reset"
OUTCOMES = {
    "change": "Could not read settings.json.",
    "reset": "settings.json was reset. The old file was kept as settings.json.bak.",
    "again": "settings.json was reset. The old file was kept as settings.json.bak.2.",
    "unchanged": "settings.json no longer has an error. Nothing was changed.",
    "refused": "Could not reset settings.json.",
}


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def seed(home, case):
    path = home / "config/settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    require(not path.exists() and not list(path.parent.glob("settings.json.bak*")),
            "The case must start with a fresh settings directory.")
    if case != "broken-runtime":
        path.write_bytes(b"not json" if case == "broken-startup" else SEED)
    if case == "broken-reset-unchanged":
        # Prepare before opening the editor. Replace just before the click.
        path.with_suffix(".valid").write_bytes(VALID)


def confirm_after_edit(home, pid):
    # Resolve the AT-SPI action before the edit. The next watcher poll will
    # remove the confirmation if it notices the valid file before the click.
    adapter = runpy.run_path(str(Path(__file__).resolve().parents[1] / "text-area/linux-atspi.py"))
    _, button = adapter["find_node"](pid, "Confirm reset", "push button")
    action = button.get_action_iface()
    require(action and action.get_n_actions(), "Confirm reset has no AT-SPI action.")
    (home / "config/settings.valid").replace(home / "config/settings.json")
    require(action.do_action(0), "Could not activate Confirm reset after the edit.")


def disk(home, phase, linux):
    path = home / "config/settings.json"
    expected = {"startup": b"not json", "runtime": RUNTIME, "unchanged": VALID,
                "cancel": SEED, "change": SEED, "refused": SEED, "reset": b"{}", "again": b"{}"}
    require(path.read_bytes() == expected[phase], f"Wrong settings.json bytes after {phase}.")
    backups = {}
    if phase in ("reset", "again"):
        backups["settings.json.bak"] = SEED
    if phase == "again":
        backups["settings.json.bak.2"] = RUNTIME
    require({p.name for p in path.parent.glob("settings.json.bak*")} == set(backups),
            f"Wrong set of backups after {phase}.")
    for name, content in backups.items():
        backup = path.with_name(name)
        require(not backup.is_symlink() and backup.read_bytes() == content,
                f"Incorrect backup bytes in {name}.")
        if linux:
            require(stat.S_IMODE(backup.stat().st_mode) == 0o600, f"{name} mode must be 0600.")


def rows(tree):
    # Support the raw UIA list and both managed-config tree readers.
    for row in tree if isinstance(tree, list) else [tree]:
        yield row
        yield from rows(row.get("children", []))


def view(tree, phase):
    nodes = list(rows(tree))
    text = {display_text(r) for r in nodes}
    buttons = {r["name"] for r in nodes if r["role"] in ("push button", "ControlType.Button")}
    position = "2, column 8" if phase.endswith("runtime") else "1, column 1"
    if phase.startswith("toast-"):
        require(f"{TITLE} at line {position}. Your settings are not applied." in text,
                "Missing exact warning toast or wrong parse position.")
        require("Open file" in buttons, "Missing toast Open file button.")
        return

    require(any(r["name"] == "Search settings" and r["role"] in ("entry", "text", "ControlType.Edit")
                for r in nodes), "Settings is not open.")
    if phase.startswith("page-"):
        body = (f"Line {position}. Your settings are not applied, and changes made here "
                "are not saved until the file is fixed.")
        require(TITLE in text and (body in text or any(
            r["name"] == TITLE and r.get("description") == body for r in nodes)),
            "Missing callout or wrong line and column.")
        require({"Open file", "Reset file"} <= buttons, "Missing Settings file actions.")
    elif phase == "confirm":
        require(BACKUP in text, "Missing accessible backup explanation.")
        require({"Confirm reset", "Cancel"} <= buttons, "Missing confirmation buttons.")
    elif phase == "cancel":
        require("Reset file" in buttons and BACKUP not in text
                and not buttons.intersection({"Confirm reset", "Cancel"}),
                "Cancel did not close the confirmation.")
    else:
        require(OUTCOMES[phase] in text, f"Missing {phase} message.")
        if phase in ("reset", "again", "unchanged"):
            require(TITLE not in text and "Reset file" not in buttons
                    and not any(t.startswith(("Line 1, column 1.", "Line 2, column 8.")) for t in text),
                    "Broken file callout remains after repair.")


def normalized(value):
    return re.sub(r"[\\/]+", "/", str(value)).casefold()


def private(text, home, markers):
    require(not any(marker in text for marker in markers), "Settings content leaked in application logs.")
    normalized_text = normalized(text)
    require("settings.json.bak" not in normalized_text, "Backup name leaked in application logs.")
    require(normalized(home) not in normalized_text, "Case home path leaked in application logs.")


def scan_record(value, home, markers):
    if isinstance(value, dict):
        for key, item in value.items():
            private(key, home, markers)
            scan_record(item, home, markers)
    elif isinstance(value, list):
        for item in value:
            scan_record(item, home, markers)
    elif isinstance(value, str):
        private(value, home, markers)


def audit(home, case, markers):
    from logs import diagnostic_paths, iter_lifecycle_lines

    logs = home / "logs"
    diagnostic = []
    for path in diagnostic_paths(logs):
        content = path.read_text(encoding="utf-8-sig", errors="replace")
        private(content, home, markers)
        diagnostic.extend(content.splitlines())

    repairs = {}
    warnings = []
    for raw in iter_lifecycle_lines(logs):
        if not raw.strip():
            continue
        row = json.loads(raw)
        if row["kind"] == "group-start":
            fields = row["fields"]
            if row["name"] in ("settings-load", "settings-reload") and "path" in fields:
                require(normalized(fields.pop("path")) == normalized(home / "config/settings.json"),
                        "Unexpected settings load/reload path.")
            if row["name"] == "settings-repair" and fields.get("kind") == "file":
                repairs[row["id"]] = []
        elif row["kind"] == "line":
            if row["level"] == "WARN" and row["message"].startswith(REFUSED):
                warnings.append(row["group"])
            if row["group"] in repairs:
                require(row["level"] != "ERROR", "ERROR in settings-repair.")
                repairs[row["group"]].append((row["level"], row["message"]))
        # Scan decoded strings, including field names, even outside feature groups.
        scan_record(row, home, markers)

    expected = {"broken-reset": 2, "broken-reset-refused": 1, "broken-reset-unchanged": 1}
    require(len(repairs) == expected.get(case, 0), "Unexpected settings-repair kind=file count.")
    if case == "broken-reset-refused":
        require(warnings == list(repairs), "Expected exactly one reset refusal WARN in settings-repair.")
        require(sum(REFUSED in line and "WARN" in line for line in diagnostic) == 1,
                "Expected one diagnostic reset refusal WARN.")
    else:
        require(not warnings, "Unexpected reset refusal WARN.")
    for events in repairs.values():
        results = [message for level, message in events if level == "DEBUG"
                   and message in ("backup written", "written", "unchanged")]
        wanted = {"broken-reset": ["backup written", "written"],
                  "broken-reset-unchanged": ["unchanged"], "broken-reset-refused": []}
        require(results == wanted[case], "Missing or incorrect result in settings-repair kind=file.")


def main():
    operation, path, phase = sys.argv[1:]
    path = Path(path)
    if operation == "seed":
        seed(path, phase)
    elif operation == "confirm-after-edit":
        confirm_after_edit(path, int(phase))
    elif operation == "disk":
        disk(path, phase, sys.platform.startswith("linux"))
    elif operation == "view":
        view(json.loads(path.read_text(encoding="utf-8-sig")), phase)
    else:
        raise SystemExit("Unknown operation")
    print(f"Verified {operation} {phase}.")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as error:
        raise SystemExit(str(error)) from None
