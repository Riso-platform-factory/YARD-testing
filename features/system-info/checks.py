"""Verify Copy System Information clipboard text and lifecycle trace."""
import getpass
import json
import os
from pathlib import Path
import re
import socket
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import iter_lifecycle_lines, lifecycle_paths

PRODUCT_LINE = "yard 0.1.0"
ABS_PATH_RE = re.compile(
    r"(?:^|[\s=\"'(\[])(?:/(?:home|Users|tmp|var|opt|root|etc|usr|mnt|proc)/|[A-Za-z]:\\)"
)


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def check_clipboard(text, home=None, hostname=None, username=None, product=PRODUCT_LINE):
    normalized = text.replace("\r\n", "\n").strip("\n")
    lines = [line for line in normalized.splitlines() if line.strip()]
    require(bool(lines), "Clipboard is empty after Copy System Information.")
    require("yard-sysinfo-sentinel" not in normalized,
            "Copy System Information did not replace the clipboard sentinel.")
    require(lines[0] == product, f"Expected first line {product!r}, saw {lines[0]!r}.")

    os_lines = [line for line in lines if line.startswith("OS: ")]
    require(len(os_lines) == 1, f"Expected one 'OS: ' line, saw {os_lines!r}.")
    os_val = os_lines[0][len("OS: "):].strip()
    require(bool(os_val) and os_val.casefold() != "unknown" and not os_val.casefold().endswith(" unknown"),
            f"Expected non-unknown OS value, saw {os_lines[0]!r}.")

    arch_lines = [line for line in lines if line.startswith("Architecture: ")]
    require(len(arch_lines) == 1 and bool(arch_lines[0][len("Architecture: "):].strip()),
            f"Expected one non-empty 'Architecture: ' line, saw {arch_lines!r}.")

    gpu_lines = [line for line in lines if line.startswith("GPU: ")]
    require(len(gpu_lines) == 1 and bool(gpu_lines[0][len("GPU: "):].strip()),
            f"Expected one non-empty 'GPU: ' line on this system, saw {gpu_lines!r}.")

    require(ABS_PATH_RE.search(normalized) is None, f"Unexpected path in system info clipboard: {normalized!r}")
    if home is not None:
        home_str = str(home)
        require(home_str not in normalized, "YARD_HOME path leaked into system info clipboard.")

    host = socket.gethostname() if hostname is None else hostname
    if host and len(host) >= 3:
        short_host = host.split(".", 1)[0]
        for candidate in dict.fromkeys((host, short_host)):
            if len(candidate) >= 3:
                require(
                    re.search(rf"(?<!\w){re.escape(candidate)}(?!\w)", normalized, re.IGNORECASE) is None,
                    f"Host name leaked into system info clipboard.",
                )

    user = getpass.getuser() if username is None else username
    if user and len(user) >= 3 and user.casefold() != "yard":
        require(
            re.search(rf"(?<!\w){re.escape(user)}(?!\w)", normalized, re.IGNORECASE) is None,
            "User name leaked into system info clipboard.",
        )

    return "Verified Copy System Information clipboard format and privacy."


def check_trace(home):
    logs = Path(home) / "logs"
    require(bool(lifecycle_paths(logs)), f"Missing lifecycle trace under {logs}")
    groups = {}
    errors = []
    warnings = []
    for raw in iter_lifecycle_lines(logs):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            break
        if row.get("kind") == "group-start" and row.get("name") == "copy-system-info":
            groups[row["id"]] = row.get("fields", {})
        elif row.get("kind") == "line" and row.get("group") in groups:
            if row.get("level") == "ERROR":
                errors.append(row.get("message", ""))
            elif row.get("level") == "WARN":
                warnings.append(row.get("message", ""))
    require(bool(groups), "Missing copy-system-info group in lifecycle trace.")
    require(not errors, f"Unexpected ERROR in copy-system-info: {errors!r}")
    require(not warnings, f"Unexpected WARN in copy-system-info: {warnings!r}")
    require(any(fields.get("gpu") is True for fields in groups.values()),
            f"Expected copy-system-info gpu=true, saw {list(groups.values())!r}")
    return "Verified copy-system-info lifecycle group with gpu=true."


def main():
    op, *args = sys.argv[1:]
    if op == "clipboard":
        text = Path(args[0]).read_text(encoding="utf-8-sig")
        home = args[1] if len(args) > 1 else None
        print(check_clipboard(text, home=home))
    elif op == "trace":
        print(check_trace(args[0]))
    else:
        raise SystemExit(f"Unknown operation: {op}")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as error:
        raise SystemExit(str(error)) from None
