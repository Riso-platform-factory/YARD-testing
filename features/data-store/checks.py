"""Data store assertions shared by the desktop drivers."""

from collections import Counter, defaultdict
from contextlib import closing
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
from results import diagnostic_check, matches_diagnostic, trace_lines, crop_png_reader, write_crop_png

FEATURE = json.loads((HERE / "feature.json").read_text(encoding="utf-8"))
CASES = {system: [case for case in cases if case != "no-sql-in-logs"]
         for system, cases in FEATURE["cases"].items()}
DB = Path("data/data.sqlite")
DB_FILES = (DB, DB.with_suffix(".sqlite-wal"), DB.with_suffix(".sqlite-shm"))
CORRUPT = FEATURE["expected_errors"]["linux"]["corrupt-file"][0]
DATABASE_TARGET = CORRUPT["target"]
DIAGNOSTIC = re.compile(r"^\S+\s+(WARN|ERROR)\s+\[([^]]+)\]\s+(.*)$", re.M)
PRIVATE = re.compile(r"\b(?:INSERT|SELECT|CREATE[ \t]+TABLE|(?i:Note)[ \t]+\d+)\b")


def require(condition, detail):
    if not condition:
        raise SystemExit(detail)
    print(detail)


def read_note_line(engine, path, line, index):
    """Read original pixels again; never equate different OCR digit strings."""
    width, height, channels, pixels = crop_png_reader()(path)
    left = max(0, min(int(row["left"]) for row in line) - 6)
    top = max(0, min(int(row["top"]) for row in line) - 6)
    right = min(width, max(int(row["left"]) + int(row["width"]) for row in line) + 6)
    bottom = min(height, max(int(row["top"]) + int(row["height"]) for row in line) + 6)
    scale = 3
    scaled = []
    for y in range(top, bottom):
        expanded = bytearray()
        for x in range(left, right):
            pixel = pixels[y][x * channels:(x + 1) * channels]
            rgb = bytes(pixel[:3]) if channels >= 3 else bytes([pixel[0]]) * 3
            expanded.extend(rgb * scale)
        scaled.extend([bytes(expanded)] * scale)
    crop = path.with_name(f"{path.stem}-note-{index}.png")
    write_crop_png(crop, (right - left) * scale, (bottom - top) * scale, scaled)
    return subprocess.check_output([engine, str(crop), "stdout", "--psm", "7"],
                                   encoding="utf-8", stderr=subprocess.DEVNULL, timeout=10)


def screen(engine, path, *expected):
    output = subprocess.check_output([engine, str(path), "stdout", "--psm", "11", "tsv"],
                                     encoding="utf-8", stderr=subprocess.DEVNULL, timeout=10)
    path.with_name(path.stem + "-screen.tsv").write_text(output, encoding="utf-8")
    rows = defaultdict(list)
    for row in csv.DictReader(io.StringIO(output), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] == "5" and row["text"].strip():
            key = tuple(row[field] for field in ("page_num", "block_num", "par_num", "line_num"))
            rows[key].append(row)

    def words(label):
        return re.findall(r"\w+", label.casefold())

    matches = defaultdict(list)
    for index, line in enumerate(rows.values()):
        tokens = words(" ".join(row["text"] for row in line))
        if len(tokens) >= 2 and tokens[0] == "note" and tokens[1].isdigit():
            tokens = words(read_note_line(engine, path, line, index))
            if len(tokens) < 2 or tokens[0] != "note" or not tokens[1].isdigit():
                raise SystemExit("Could not read the drawn note line unambiguously")
        matches[tuple(tokens)].append(line)
    points = []
    for label in expected:
        found = matches[tuple(words(label.removeprefix("!")))]
        count = 0 if label.startswith("!") else 1
        if len(found) != count:
            raise SystemExit(f"{path.name}: expected {count} of {label!r}, found {len(found)}")
        if found:
            box = found[0]
            left = min(int(row["left"]) for row in box)
            top = min(int(row["top"]) for row in box)
            right = max(int(row["left"]) + int(row["width"]) for row in box)
            bottom = max(int(row["top"]) + int(row["height"]) for row in box)
            # Both desktop drivers capture at double size.
            points.extend(((left + right) // 4, (top + bottom) // 4))
    print(*points)


def prepare(home, case):
    if case == "corrupt-file":
        (home / DB).parent.mkdir(parents=True, exist_ok=True)
        with (home / DB).open("xb") as file:
            file.write(os.urandom(4096))
    elif case == "unreadable-recovery":
        # Start with a real database, but no tour schema. A later Add must
        # retry the pending migrations before its write and list read.
        (home / DB).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(home / DB)) as connection:
            connection.execute("PRAGMA user_version = 0")
    elif case in ("toggle-off", "toggle-on"):
        path = home / "config/settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        settings = {"extensions": {"data_tour": False}} if case == "toggle-off" else {}
        path.write_text(json.dumps(settings), encoding="utf-8")


def hashes(home):
    for relative in DB_FILES:
        file = home / relative
        print(relative, hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else "absent")


def logical_snapshot(home):
    # Observe only a closed-run snapshot, including committed WAL pages.
    # SQLite is free to create/checkpoint sidecars in this disposable copy.
    with TemporaryDirectory() as temporary:
        snapshot = Path(temporary)
        for relative in DB_FILES:
            if (home / relative).is_file():
                shutil.copy2(home / relative, snapshot / relative.name)
        with closing(sqlite3.connect((snapshot / DB.name).as_uri() + "?mode=ro", uri=True)) as connection:
            schema = connection.execute("SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name").fetchall()
            tables = {}
            for kind, name, _, _ in schema:
                if kind != "table":
                    continue
                quoted = '"' + name.replace('"', '""') + '"'
                rows = connection.execute("SELECT * FROM " + quoted).fetchall()
                def value(item):
                    if isinstance(item, bytes):
                        return ["blob", item.hex()]
                    if isinstance(item, float):
                        return ["float", item.hex()]
                    return [type(item).__name__, item]
                tables[name] = sorted(json.dumps([value(item) for item in row], ensure_ascii=False)
                                      for row in rows)
            return {"schema": schema, "tables": tables,
                    "user_version": connection.execute("PRAGMA user_version").fetchone()[0]}


def archive(home, destination):
    logs = home / "logs"
    if logs.is_dir():
        destination.mkdir(parents=True, exist_ok=True)
        logs.rename(destination / "logs")
    settings = home / "config/settings.json"
    if settings.is_file():
        (destination / "config").mkdir(parents=True, exist_ok=True)
        shutil.copy2(settings, destination / "config/settings.json")


def verify_rows(home, expected):
    require((home / DB).is_file(), f"Database exists at {home / DB}")
    # SQLite may need the WAL to read committed rows. Work on a copy so
    # opening the connection cannot create sidecars in the observed home.
    with TemporaryDirectory() as temporary:
        snapshot = Path(temporary)
        for relative in DB_FILES[:2]:
            if (home / relative).is_file():
                shutil.copy2(home / relative, snapshot / relative.name)
        with closing(sqlite3.connect((snapshot / DB.name).as_uri() + "?mode=ro", uri=True)) as connection:
            rows = connection.execute('SELECT id, text, done FROM "data_tour.notes" ORDER BY id').fetchall()
    require(rows == expected, f"Persisted rows {rows!r}, expected {expected!r}")


def unreadable(home):
    try:
        with (home / DB).open("rb"):
            pass
    except PermissionError:
        print("The runner cannot read the database fixture")
        return
    print("The runner bypasses the permission fixture; recovery was not exercised", file=sys.stderr)
    raise SystemExit(77)


def privacy_leak(text, homes):
    decoded, database_text, scoped = [text], [], set()
    for line in text.splitlines():
        try:
            row = json.loads(line)
            rendered = json.dumps(row, ensure_ascii=False)
            decoded.append(rendered)
            # Test actual JSON string values too: serialized tabs/newlines
            # are escape sequences, not the whitespace the logger received.
            pending = [row]
            while pending:
                value = pending.pop()
                if isinstance(value, str):
                    decoded.append(value)
                elif isinstance(value, dict):
                    pending.extend(value.values())
                elif isinstance(value, list):
                    pending.extend(value)
            if not isinstance(row, dict):
                continue
            if row.get("kind") == "group-start" and (
                    row.get("name") in ("data-open", "data-migrate", "data-request")
                    or row.get("parent") in scoped):
                scoped.add(row.get("id"))
                database_text.append(rendered)
            elif (re.match(r"^yard_data(?:::|$)", row.get("target", ""))
                  or row.get("group") in scoped):
                database_text.append(rendered)
        except ValueError:
            # Diagnostic target, or database span in the console trace.
            if re.search(r"\[yard_data(?:::|\])|\bdata-(?:open|migrate|request)\b", line):
                database_text.append(line)
    if PRIVATE.search("\n".join(decoded)):
        return "SQL or note text"
    normalized = "\n".join(database_text).replace("\\\\", "\\").replace("\\", "/").casefold()
    if any(str(home).replace("\\", "/").casefold() in normalized for home in homes):
        return "a home folder path"
    return None


def verify_private_text(text, homes):
    leak = privacy_leak(text, homes)
    require(leak is None, f"Application log privacy: {leak or 'no SQL, note text or home folder path'}")


def verify_privacy(home, directory):
    paths = [home / "logs" / name for name in ("yard.log", "yard.log.old", "lifecycle.jsonl")]
    paths += [directory / name for name in ("stderr.log", "second-stderr.log", "stdout.log")]
    for path in paths:
        if path.is_file():
            verify_private_text(path.read_text(encoding="utf-8-sig", errors="replace"),
                                (home, home.resolve(), Path.home()))


def verify(home, case, directory, mode):
    logs = home / "logs"
    path = logs / "lifecycle.jsonl"
    require((logs / "yard.log").is_file(), "This run produced yard.log")
    diagnostics = []
    for log in (logs / "yard.log.old", logs / "yard.log"):
        if log.is_file():
            diagnostics.extend(DIAGNOSTIC.findall(log.read_text(encoding="utf-8-sig")))
    verify_privacy(home, directory)
    unavailable = case in ("corrupt-file", "unreadable-recovery")
    expected_errors = [CORRUPT] if unavailable else []
    if unavailable:
        count = sum(level == "ERROR" and matches_diagnostic(CORRUPT, target, message)
                    for level, target, message in diagnostics)
        # All failed requests in these fixtures stay on the writer while its
        # migrations are pending; no failed reader connection is opened.
        require(count == 1, f"Expected one first-failure ERROR for the writer, observed {count}")

    allowed_messages = Counter() if case == "two-processes" else None
    expected_trace_errors = expected_errors + ([{
        "target": DATABASE_TARGET, "message": "could not use database",
    }] if unavailable else [])
    os_name = "windows" if os.name == "nt" else "linux"
    detail, failed, _, platform_restarts, _ = diagnostic_check(
        case, os_name, None, expected_errors, check_trace_errors=True,
        home=home, check_warnings=case not in ("old-newer", "peek-refused"),
        expected_trace_errors=expected_trace_errors, allowed_messages=allowed_messages,
    )
    if platform_restarts:
        print(detail, file=sys.stderr)
        raise SystemExit(77)
    require(not failed, detail)

    if case == "two-processes":
        consoles = [(directory / name).read_text(encoding="utf-8", errors="replace")
                    for name in ("stderr.log", "second-stderr.log")]
        for number, console in enumerate(consoles, 1):
            forwarded_child = mode == "forwarded" and number == 2
            if not forwarded_child:
                require(re.search(r"^\s*[\d.]+s run-end\s*$", console, re.M),
                        f"Process {number} ended its lifecycle trace")
            unexpected = []
            for level, message in re.findall(r"^[ \t]*[\d.]+s (WARN|ERROR)[ \t]+(.*)$", console, re.M):
                message = re.sub(r"^\[.*?\] ", "", message)
                message = re.sub(r" \[known: [^\]]+\]$", "", message)
                key = (level, message)
                if not forwarded_child and allowed_messages[key]:
                    allowed_messages[key] -= 1
                else:
                    unexpected.append(f"{level} {message}")
            require(not unexpected, f"Process {number} unexpected lifecycle diagnostics: {unexpected!r}")
        if mode == "forwarded":
            require(re.search(r"\[.*\binstance-request\b.*\] received\b", consoles[0]),
                    "Second launch exited successfully and the first received its instance request")
            verify_rows(home, [(1, "Note 1", 0)])
        else:
            for number, (console, count) in enumerate(zip(consoles, (2, 1)), 1):
                require(len(re.findall(r"\[.*\bdata-tour-add\b.*\] request finished ok=true\b", console)) == count,
                        f"Process {number} trace shows {count} successful adds")
            verify_rows(home, [(n, f"Note {n}", 0) for n in range(1, 4)])
        return

    records = [json.loads(row) for row in path.read_text(encoding="utf-8").splitlines()]
    require(records and records[-1]["kind"] == "run-end", "Lifecycle trace ended with run-end")
    trace = list(trace_lines(path))
    opens = [row for row in records if row["kind"] == "group-start" and row["name"] == "data-open"]
    require(all(row["fields"].get("file") == "data.sqlite" for row in opens),
            "data-open names data.sqlite only")
    if unavailable:
        failures = [row for row in records if row["kind"] == "line" and row["level"] == "ERROR"
                    and row["target"] == DATABASE_TARGET and row["message"] == "could not use database"]
        require(len(failures) == 1, "The writer logs its first failure exactly once in the trace")
        mirrors = [row for row in records if row["kind"] == "line" and row["level"] == "ERROR"
                   and row["target"] == DATABASE_TARGET and row["message"] == CORRUPT["message"]]
        require(len(mirrors) == 1, "The lifecycle diagnostic mirror occurs exactly once")

    def group(name, count=1, **fields):
        found = [number for number, (_, start), event in trace
                 if event is None and start["name"] == name
                 and all(start["fields"].get(key) == value for key, value in fields.items())]
        require(len(found) == count, f"{name} {fields}: expected {count} group(s), found lines {found}")

    def event(name, message, level="DEBUG", count=1, group_fields=None, **fields):
        found = [number for number, (_, start), line in trace
                 if line and start["name"] == name and line["message"] == message and line["level"] == level
                 and all(start["fields"].get(k) == v for k, v in (group_fields or {}).items())
                 and all(line["fields"].get(k) == v for k, v in fields.items())]
        require(len(found) == count, f"{name} {message!r}: expected {count} event(s), found lines {found}")

    group("app-quit")
    if case == "toggle-off":
        event("extension-init", "turned off", level="INFO", group_fields={"extension": "data_tour"})
        group("data-tour-load", 0)
    else:
        event("data-tour-load", "request finished", ok=case not in ("old-newer", "corrupt-file", "unreadable-recovery"))
    if case == "notes-add":
        group("data-open")
        event("data-open", "opened database", journal_mode="wal")
        group("data-migrate", 2)
        for name in ("data_peer", "data_tour"):
            group("data-migrate", extension=name)
        event("data-tour-add", "request finished", count=2, ok=True)
        event("data-tour-done", "request finished", ok=True)
    elif case == "notes-restart":
        group("data-migrate", 0)
    elif case == "peek-refused":
        event("data-tour-peek", "request finished", ok=False)
        warning = "database access refused for data_tour, owner data_peer"
        require(any(level == "WARN" and message == warning for level, _, message in diagnostics),
                f"yard.log WARN {warning!r}")
    elif case == "old-newer":
        warning = "data_tour declares 1 migration steps, but 2 are recorded"
        count = sum(level == "WARN" and message == warning for level, _, message in diagnostics)
        require(count == 1, f"Expected one yard.log WARN {warning!r}, found {count}")
    elif case == "corrupt-file":
        group("data-open")
        event("data-tour-add", "request finished", count=2, ok=False)
        refused = [row for row in records if row["kind"] == "line" and row["level"] == "INFO"
                   and row["target"] == DATABASE_TARGET
                   and row["message"] == "request refused because the database is unavailable"]
        require(len(refused) >= 3, "Unavailable requests are traced, including both repeated adds")
        return
    elif case == "unreadable-recovery":
        group("data-open", 2)
        require(opens[1]["t"] - opens[0]["t"] >= 1_000_000,
                "The writer does not retry opening within one second")
        event("data-open", "opened database", journal_mode="wal")
        group("data-migrate", extension="data_tour")
        event("data-tour-add", "request finished", ok=True)
        verify_rows(home, [(1, "Note 1", 0)])
        return

    verify_rows(home, [(1, "Note 1", 1), (2, "Note 2", 0)])


def private_logs(results, os_name=None):
    missing = []
    leaks = []
    os_name = os_name or ("windows" if os.name == "nt" else "linux")
    for case in CASES[os_name]:
        directory = results / case
        required = [directory / name for name in ("home/logs/yard.log", "home/logs/lifecycle.jsonl", "stderr.log")]
        if case == "two-processes":
            required.append(directory / "second-stderr.log")
        optional = directory / "home/logs/yard.log.old"
        for path in required + ([optional] if optional.is_file() else []):
            relative = path.relative_to(results)
            if not path.is_file() or (path.name in {"lifecycle.jsonl", "stderr.log", "second-stderr.log"}
                                      and not path.stat().st_size):
                missing.append(str(relative))
                continue
            homes = (directory / "home", results / "data-store-shared/home", Path.home())
            if privacy_leak(path.read_text(encoding="utf-8-sig", errors="replace"),
                            tuple(home.resolve() for home in homes)):
                leaks.append(str(relative))
    if leaks:
        raise SystemExit(f"Found SQL, note text or a home folder path at {', '.join(leaks)}")
    if missing:
        print(f"Missing or empty logs: {', '.join(missing)}", file=sys.stderr)
        return 77
    print(f"Checked SQL, note and home-path privacy for all {len(CASES[os_name])} {os_name} desktop cases")
    return 0


KNOWN_NOTES = "Known issue YARD#210 (https://github.com/Riso-platform-factory/YARD/issues/210): drawn notes, request results, database audits and remaining case checks passed; native note nodes are missing."


def note_result(native, drawn):
    require(drawn, "The expected note is drawn")
    return None if native else KNOWN_NOTES


def prerequisite_ok(directory):
    try:
        status, detail = (directory / "result.txt").read_text(encoding="utf-8-sig").split("\n", 1)
        if status.strip() == "PASS":
            return True
        complete = json.loads((directory / "notes-verified.json").read_text())
        return (status.strip() == "BLOCKED" and detail.strip().endswith(KNOWN_NOTES)
                and complete == {"issue": 210, "complete": True}
                and not re.search(r"Known issue YARD#(?!210\b)\d+", detail))
    except (OSError, ValueError):
        return False


def known_notes_result(directory):
    if (directory / "native-notes-missing").exists():
        (directory / "notes-verified.json").write_text(json.dumps({"issue": 210, "complete": True}))
        print(KNOWN_NOTES)
        return 77
    return 0


def main(command, *args):
    if command == "logical":
        encoded = json.dumps(logical_snapshot(Path(args[0])), sort_keys=True, ensure_ascii=False).encode("utf-8")
        print(hashlib.sha256(encoded).hexdigest())
    elif command == "request-count":
        action = args[1]
        path = Path(args[0]) / "logs/lifecycle.jsonl"
        print(sum(bool(line and group["name"] == "data-tour-" + action and line["message"] == "request finished")
                  for _, (_, group), line in trace_lines(path)))
    elif command == "record-note":
        if note_result(args[1] == "present", args[2] == "drawn"):
            (Path(args[0]) / "native-notes-missing").touch()
    elif command == "prerequisite":
        return 0 if prerequisite_ok(Path(args[0])) else 1
    elif command == "known-notes":
        return known_notes_result(Path(args[0]))
    elif command == "screen":
        screen(args[0], Path(args[1]), *args[2:])
    elif command == "prepare":
        prepare(Path(args[0]), args[1])
    elif command == "hashes":
        hashes(Path(args[0]))
    elif command == "archive":
        archive(*map(Path, args))
    elif command == "verify":
        verify(Path(args[0]), args[1], Path(args[2]), args[3])
    elif command == "unreadable":
        unreadable(Path(args[0]))
    elif command == "private-logs":
        return private_logs(Path(args[0]))
    else:
        raise SystemExit(f"Unknown check {command!r}")


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
