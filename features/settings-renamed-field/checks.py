"""Evidence for reading a former settings key and editing it in place."""
import json
from pathlib import Path
import re
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


SEED = b"""{
  "settings_tour": {
    // the size of the card's text
    "text_size": 20,
    "greeting": "hi"
  }
}
"""
EDITED = SEED.replace(b'"text_size": 20', b'"size": 21')
WARNING = "section settings_tour field text_size was renamed to size"


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def seed(home):
    path = home / "config/settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    require(not path.exists(), "Expected a fresh settings file.")
    path.write_bytes(SEED)
    (home.parent / "seed.jsonc").write_bytes(SEED)


def disk(home, phase):
    expected = {"before": SEED, "after": EDITED}[phase]
    require((home / "config/settings.json").read_bytes() == expected,
            f"Unexpected settings.json bytes {phase} the click.")


def view(statuses, phase):
    expected = {"before": "size: 20", "after": "size: 21"}[phase]
    sizes = [text for text in statuses if text.startswith("size:")]
    require(sizes == [expected], f"Expected one card status {expected!r}, saw {sizes!r}.")


def private(payload):
    # Only check the message and its fields. A timestamp or group id can contain 20.
    require(not ("text_size" in payload and re.search(r"\b20\b", payload)),
            "A log record exposed the former field's value.")


def audit(home, finished):
    logs = home / "logs"
    warnings = 0
    for path in logs.glob("yard.log*"):
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            match = re.match(r"^\S+\s+(\w+)\s+\[[^]]+\]\s+(.*)$", line)
            private(match[2] if match else line)
            if match and match[1] == "WARN" and match[2] == WARNING:
                warnings += 1
    require(warnings == 1, f"Expected one diagnostic rename WARN, saw {warnings}.")

    registrations = set()
    warned = False
    last = None
    from logs import lifecycle_paths
    for trace_path in lifecycle_paths(logs):
        with trace_path.open(encoding="utf-8-sig") as trace:
            for raw in trace:
                if not finished and not raw.endswith("\n"):
                    break  # The live writer may still be appending the last record.
                row = json.loads(raw)
                last = row["kind"]
                fields = row.get("fields", {})
                private(json.dumps([row.get("name"), row.get("message"), fields]))
                if (last == "group-start" and row["name"] == "settings-register"
                        and fields.get("section") == "settings_tour"):
                    registrations.add(row["id"])
                elif last == "group-end":
                    registrations.discard(row["id"])
                elif (last == "line" and row["group"] in registrations
                      and row["level"] == "WARN" and row["message"] == "deprecated settings field"):
                    warned = True
    require(warned, "Missing deprecated settings field WARN in settings-register for settings_tour.")
    if finished:
        require(last == "run-end", "Lifecycle trace did not end with run-end.")
        for name in ("stdout.log", "stderr.log"):
            console = home.parent / name
            if console.exists():
                for line in console.read_text(encoding="utf-8", errors="replace").splitlines():
                    private(re.sub(r"^\s*[\d.]+s\s+", "", line))


def finish(home, system):
    if system == "windows":
        code = (home.parent / "exit-code.txt").read_text(encoding="ascii").strip()
        require(code == "0", f"Expected yard.exe exit code 0, saw {code!r}.")
    audit(home, finished=True)
    disk(home, "after")


def main():
    operation, path, *args = sys.argv[1:]
    path = Path(path)
    if operation == "seed":
        seed(path)
    elif operation == "view":
        view(json.loads(path.read_text(encoding="utf-8-sig")), *args)
    elif operation == "disk":
        disk(path, *args)
    elif operation == "startup":
        audit(path, finished=False)
    elif operation == "finish":
        finish(path, *args)
    else:
        raise SystemExit("Unknown operation")
    print("Verified", operation, *args)


if __name__ == "__main__":
    try:
        main()
    except AssertionError as error:
        raise SystemExit(str(error)) from None
