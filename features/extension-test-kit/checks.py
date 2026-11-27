"""Run the extension test kit checks on either runner."""

import ctypes
import os
from pathlib import Path
import re
import subprocess
import sys


RUNS = 50
BINARY = re.compile(r"^\s*Running .+ \((.+)\)\s*$")
COUNTS = re.compile(
    r"^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored; "
    r"(\d+) measured; (\d+) filtered out"
)
SHORTCUT = re.compile(r"^test shortcut_opens_the_command_palette \.\.\. ok$", re.MULTILINE)
STARTER_TEST = "generated_application_checks_in_a_copy_of_the_workspace"


def cargo(source, *args, target_dir=None):
    command = ("cargo", *args)
    env = {**os.environ, "CARGO_TERM_COLOR": "never"}
    if target_dir is not None:
        env["CARGO_TARGET_DIR"] = str(target_dir)
    try:
        result = subprocess.run(
            command, cwd=source, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", env=env,
        )
        return result.returncode, result.stdout
    except OSError as error:
        return 1, f"{error}\n"


def write_case(results, name, passed, detail, evidence, output=None):
    directory = results / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "result.txt").write_text(f"{'PASS' if passed else 'FAIL'}\n{detail}\n", encoding="utf-8")
    (directory / "checks.txt").write_text(evidence + "\n", encoding="utf-8")
    if output is not None:
        (directory / "stdout.log").write_text(output, encoding="utf-8")
    print(f"{name}: {detail}", flush=True)


def suite(source, results):
    status, output = cargo(source, "test", "-p", "yard_test")
    counts = []
    binary = None
    for line in output.splitlines():
        match = BINARY.match(line)
        if match:
            binary = Path(match[1]).name
        elif line.lstrip().startswith("Doc-tests "):
            binary = None
        elif binary and (match := COUNTS.match(line)):
            counts.append((binary, tuple(map(int, match.groups()))))
            binary = None

    total = sum(numbers[0] for _, numbers in counts)
    passed = status == 0 and len(counts) == 13 and total == 42 and not any(
        numbers[1] for _, numbers in counts
    )
    detail = f"Cargo exit {status}. Parsed {len(counts)} of 13 test binaries and {total} of 42 passing tests."
    evidence = "\n".join(
        f"{name}: {p} passed, {f} failed, {i} ignored, {m} measured, {s} filtered out"
        for name, (p, f, i, m, s) in counts
    )
    write_case(results, "yard-test-suite", passed, detail + "\n" + evidence, evidence, output)


def palette(source, results):
    status, output = cargo(source, "test", "-p", "command_palette")
    shortcut_passed = bool(SHORTCUT.search(output))
    observation = "passed" if shortcut_passed else "missing from Cargo's passing tests"
    detail = f"Cargo exit {status}. shortcut_opens_the_command_palette {observation}."
    write_case(results, "palette-kit", status == 0 and shortcut_passed, detail, detail, output)


def no_dev(source, results):
    outcomes = []
    logs = []
    for action, package in (("test", "command_palette"), ("check", "yard")):
        args = (action, "-p", package, "--no-default-features")
        status, output = cargo(source, *args)
        outcomes.append(status)
        logs.append(f"$ cargo {' '.join(args)}\nExit {status}\n{output}")
    detail = f"Command palette test exit {outcomes[0]}. YARD check exit {outcomes[1]}."
    write_case(results, "no-dev", not any(outcomes), detail, detail, "\n".join(logs))


def repeat(source, results):
    for run in range(1, RUNS + 1):
        status, output = cargo(source, "test", "-q", "-p", "yard_test")
        if status:
            detail = f"{run - 1}/{RUNS} runs passed. Run {run} exited {status}."
            write_case(results, "repeat", False, detail, detail, output)
            return
    detail = f"All {RUNS}/{RUNS} consecutive runs passed."
    write_case(results, "repeat", True, detail, detail)


def temp_root():
    if os.name != "nt":
        return Path(os.environ.get("TMPDIR", "/tmp"))
    # Match Rust's Windows temp directory lookup.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_temp_path = getattr(kernel, "GetTempPath2W", kernel.GetTempPathW)
    buffer = ctypes.create_unicode_buffer(32768)
    if not get_temp_path(len(buffer), buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(buffer.value)


def homes(root):
    return {path.name for path in root.iterdir()
            if path.name.startswith(("yard-test", ".tmp")) and path.is_dir()}


def snapshot(root):
    try:
        return homes(root), None
    except OSError as error:
        return set(), str(error)


def check_homes(results, root, before, after):
    old, before_error = before
    new, after_error = after
    errors = [error for error in (before_error, after_error) if error]
    leftovers = sorted(new - old)
    detail = (
        "Could not compare temporary homes." if errors
        else f"{len(leftovers)} new temporary home directories remained."
    )
    evidence = "\n".join([
        f"Temporary folder {root}",
        "Before", *sorted(old),
        "After", *sorted(new),
        "New entries", *leftovers, *errors,
    ])
    write_case(results, "temp-homes", not (errors or leftovers), detail, evidence)


def new_app_starter(source, results):
    # The test forwards this path to Cargo running in the copied workspace.
    target_root = source / (os.environ.get("CARGO_TARGET_DIR") or "target")
    status, output = cargo(
        source, "test", "-p", "xtask", "--test", "new_app_builds", "--", "--ignored",
        target_dir=(target_root / "new-app-starter").resolve(),
    )
    starter_passed = f"test {STARTER_TEST} ... ok" in output.splitlines()
    observation = "passed" if starter_passed else "missing from Cargo's passing tests"
    detail = f"Cargo exit {status}. {STARTER_TEST} {observation}."
    write_case(results, "new-app-starter", status == 0 and starter_passed, detail, detail, output)


def main(source, results):
    try:
        root = source / temp_root()
        before = snapshot(root)
    except OSError as error:
        root = None
        before = set(), str(error)
    suite(source, results)
    palette(source, results)
    no_dev(source, results)
    repeat(source, results)
    after = snapshot(root) if root is not None else (set(), None)
    check_homes(results, root, before, after)
    new_app_starter(source, results)


if __name__ == "__main__":
    main(*[Path(arg).resolve() for arg in sys.argv[1:]])
