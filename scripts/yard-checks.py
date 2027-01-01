"""Plan, execute and reconcile the manual YARD checks. Python standard library only."""

import argparse
from collections import Counter
from datetime import datetime
import html
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

REPO = "Riso-platform-factory/YARD-testing"
RUNNERS = {"macos": "macos-15", "linux": "ubuntu-24.04", "windows": "windows-2025"}
# At most 17 workers plus one Linux job watching for unassigned runners.
SHARDS = {"macos": 4, "linux": 5, "windows": 6}
# Run 52949949868, in minutes. Estimate warm work separately from setup.
COLD_MINUTES = {"macos": 9, "linux": 6, "windows": 10}
# Probe 52947127687 stopped at 42.52 GiB on macOS. Linux and Windows
# had 53 and 171 GiB free after both large suites. Keep old plans replayable.
BATCH = {"macos": 64, "linux": 120, "windows": 120}
MAC_IMAGES = ("macos-15", "macos-26")
RESERVE = 1024**3
STALL_SECONDS = 10 * 60
FEATURES = {"quick": ["default"], "full": ["default", "no-default-features"]}
ROOT = Path("yard")
DATA = Path("checks")


def validate(ref, mode, packages, systems):
    if not re.fullmatch("[0-9a-fA-F]{40}", ref):
        raise ValueError("yard_ref must be a full 40-character commit SHA")
    if mode not in FEATURES or bool(packages) != (mode == "quick"):
        raise ValueError("choose full without packages or quick with named packages")
    if len(set(packages)) != len(packages) or any(
        not re.fullmatch("[A-Za-z0-9_][A-Za-z0-9_-]*", p) for p in packages
    ):
        raise ValueError("invalid or duplicate package")
    if not systems or len(set(systems)) != len(systems) or set(systems) - RUNNERS.keys():
        raise ValueError("choose each of macos, linux, windows at most once")


def inputs():
    e = os.environ
    args = (e["YARD_REF"], e["MODE"], e["PACKAGES"].split(), e["SYSTEMS"].replace(",", " ").split())
    validate(*args)
    return args


def targets(package):
    """Map stable target names to Cargo's package-relative Running headings."""
    folder = Path(package["manifest_path"]).parent
    result = {}
    for t in package["targets"]:
        kind, name = t["kind"][0], t["name"]
        if t["test"]:
            path = Path(t["src_path"]).relative_to(folder).as_posix()
            result[f"{kind}:{name}"] = path
        if t["doctest"]:
            result[f"doc:{name}"] = None
    return result


def minutes(package, inventory, mode, system):
    # Command start timestamps in the first full run. Linux yard_app took
    # 34 minutes cold. The Windows tour builds failed early, so charge them
    # the Linux cost scaled by the Windows/Linux shell and UI ratios.
    n = sum(k.startswith("test:") for k in inventory)
    measured = {  # integration count, Linux, Windows, macOS (extrapolated)
        "yard_shell": (299, 13, 32, 26), "yard_ui": (233, 10.5, 20, 21),
        "yard": (121, 9, 20, 18), "yard_app": (48, 28, 13, 10),
        "settings_editor": (41, 3, 5, 6), "xtask": (56, 3, 6, 6),
    }
    if package in measured:
        old, linux, windows, macos = measured[package]
        estimate = {"linux": linux, "windows": windows, "macos": macos}[system] * max(1, n / old)
    else:
        estimate = (0.22 + n * 0.07) * (1 if system == "linux" else 2)
    if mode == "full":
        return estimate
    # Quick run 52954260378 measured 11.9 and 16.3 minutes including setup.
    if package == "yard_shell" and system in ("linux", "windows"):
        return (6 if system == "linux" else 6.5) * max(1, n / 299)
    return estimate * 0.6


def plan(metadata, ref, mode, packages, systems):
    validate(ref, mode, packages, systems)
    import tomllib

    workspace = set(metadata["workspace_members"])
    inventory, custom = {}, {}
    for p in metadata["packages"]:
        name = p["name"]
        if p["id"] not in workspace or (packages and name not in packages):
            continue
        inventory[name] = targets(p)
        # Cargo metadata omits harness=false. These programs may be silent
        # when successful and do not take libtest options.
        with open(p["manifest_path"], "rb") as f:
            custom[name] = ["test:" + t["name"] for t in tomllib.load(f).get("test", [])
                            if not t.get("harness", True) and t.get("test", True)]
    if not inventory or set(packages) - inventory.keys():
        raise ValueError("no workspace packages or unknown package requested")
    jobs = {}
    for system in systems:
        costs = {p: minutes(p, ts, mode, system) for p, ts in inventory.items()}
        mac = system == "macos"
        size = min(SHARDS[system], len(inventory))
        separate = not mac
        if mac:
            # Leave two minutes for planning/reporting. Share app and lint
            # with tests, or use a second Mac for them on a long quick suite.
            budget = (58 if mode == "full" else 23) - COLD_MINUTES[system]
            needed = math.ceil((sum(costs.values()) + 10) / budget)
            size = min(size, needed)
            separate = size == 1 and needed > 1
        if separate:
            jobs[system + "-lint"] = dict(system=system, kind="lint", packages=[],
                                          app=mac, minutes=COLD_MINUTES[system] + (10 if mac else 1))
        groups = [[] for _ in range(size)]
        loads = [0.0] * size
        app_slot = None if separate else max(0, size-2)
        lint_slot = None if separate else size-1
        if not separate:
            loads[lint_slot] += 6
            loads[app_slot] += 4
        for index, name in enumerate(sorted(costs, key=lambda p: (-costs[p], p))):
            slot = index if index < size else loads.index(min(loads))
            groups[slot].append(name)
            loads[slot] += costs[name]
        for i, group in enumerate(groups):
            jobs[f"{system}-test-{i+1}"] = dict(
                system=system, kind="test", packages=group,
                app=i == app_slot, lint=i == lint_slot,
                minutes=round(loads[i] + COLD_MINUTES[system], 1))
    return dict(yard_ref=ref.lower(), mode=mode, systems=systems, batch=BATCH, fetch=True,
                features=FEATURES[mode], inventory=inventory, custom=custom, jobs=jobs)


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def create_plan():
    args = inputs()
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip() != args[0].lower():
        raise ValueError("checkout does not match yard_ref")
    meta = subprocess.check_output(["cargo", "metadata", "--no-deps", "--locked",
                                    "--format-version", "1"], cwd=ROOT)
    data = plan(json.loads(meta), *args)
    write(DATA / "plan.json", data)
    output_matrix(matrix_for(data))


def matrix_for(data):
    rows = []
    mac = 0
    for key, job in data["jobs"].items():
        runner = RUNNERS[job["system"]]
        if job["system"] == "macos":
            runner = MAC_IMAGES[mac % 2]
            mac += 1
        rows.append(dict(id=key, name=key, runner=runner, kind=job["kind"], app=job["app"]))
    return rows


def output_matrix(matrix):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        if matrix:
            print("matrix=" + json.dumps({"include": matrix}), file=f)


def github_jobs():
    env = os.environ
    url = (f"https://api.github.com/repos/{REPO}/actions/runs/{env['GITHUB_RUN_ID']}"
           f"/attempts/{env['GITHUB_RUN_ATTEMPT']}/jobs?per_page=100")
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + env["GH_TOKEN"]})
    for retry in range(4):
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return {j["name"]: j for j in json.load(response)["jobs"]}
        except (OSError, ValueError, KeyError):
            if retry < 3:
                time.sleep(2 ** retry)
    return None


def unassigned(status):
    # GitHub set started_at even for the four jobs that never got a Mac.
    return (status.get("status") == "completed" and status.get("runner_id") == 0
            and status.get("runner_name") in ("", None) and status.get("steps") == []
            and status.get("conclusion") in ("cancelled", "failure", "timed_out"))


def retry_matrix(rows, statuses, number):
    if number not in (1, 2):
        return []
    retries = []
    for row in rows:
        if unassigned(statuses.get(row["name"], {})):
            runner = row["runner"]
            if runner in MAC_IMAGES:
                runner = MAC_IMAGES[1 - MAC_IMAGES.index(runner)]
            retries.append(dict(row, name=f"{row['id']} retry {number}", runner=runner))
    return retries


def watch():
    # Observe acquisition alongside the builds. Waiting for the slowest test
    # before requeuing would add an entire suite to the critical path.
    rows = json.loads(os.environ["PENDING"])["include"]
    number = int(os.environ["RETRY"])
    deadline = time.monotonic() + 25 * 60
    while True:
        statuses = github_jobs()
        if statuses is None:
            print("Unable to verify runner assignment. No jobs will be requeued.")
            return
        pending = [statuses.get(row["name"], {}) for row in rows]
        if all(s.get("runner_id") or s.get("status") == "completed" for s in pending):
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(30)
    output_matrix(retry_matrix(rows, statuses, number))


def commands(data, job):
    if job["packages"] and data.get("fetch"):
        yield ["cargo", "fetch", "--locked"], "", "", {}
    if job["kind"] == "lint" or job.get("lint"):
        if job["system"] == "linux":
            yield ["cargo", "fmt", "--all", "--check"], "", "", {}
        yield ["cargo", "clippy", "--workspace", "--all-targets", "--keep-going", "--", "-D", "warnings"], "", "", {}
        yield ["cargo", "clippy", "--workspace", "--lib", "--bins", "--keep-going", "--", "-D",
               "clippy::disallowed_methods"], "", "", {}
        yield ["cargo", "check", "-p", "yard", "--no-default-features"], "", "", {}
    if job["kind"] == "app" or job.get("app"):
        yield ["cargo", "build", "--locked", "-p", "yard"], "", "", {}
    for name in job["packages"]:
        ts = data["inventory"][name]
        custom = data["custom"][name]
        tests = [k for k in ts if k.startswith("test:") and k not in custom]
        # The first run used 32 on Windows and did not persist batch sizes.
        limit = data.get("batch", dict(BATCH, windows=32))[job["system"]]
        groups = [([], ts)]
        if len(tests) > limit or custom:
            groups = []
            units = [k for k in ts if k.startswith(("lib:", "bin:"))]
            if units:
                flags = (["--lib"] if any(k.startswith("lib:") for k in units) else []) + ["--bins"]
                groups.append((flags, units))
            for i in range(0, len(tests), limit):
                batch = tests[i:i + limit]
                groups.append(([s for k in batch for s in ("--test", k.split(":", 1)[1])], batch))
            for k in custom:
                groups.append((["--test", k.split(":", 1)[1]], [k]))
            for k in ts:
                kind, target = k.split(":", 1)
                if kind == "doc":
                    groups.append((["--doc"], [k]))
                elif kind not in ("test", "lib", "bin"):
                    groups.append((["--" + kind, target], [k]))
        for feature in data["features"]:
            base = ["cargo", "test", "--locked", "--no-fail-fast", "-p", name]
            if feature != "default":
                base.append("--no-default-features")
            for flags, keys in groups:
                extra = [] if any(k in custom for k in keys) else ["--", "--show-output"]
                yield base + flags + extra, name, feature, {k: ts[k] for k in keys}


def public(text):
    for path in (os.environ.get("GITHUB_WORKSPACE"), str(Path.home())):
        if path:
            text = text.replace(path, "~").replace(path.replace("\\", "/"), "~")
    text = re.sub(r"(?i)(?:github_pat_|gh[pousr]_)[\w-]+|https?://[^/\s@]+@", "[redacted]", text)
    secret = r"(?:[\w-]+[_-])?(?:token|password|secret|authorization|api[_-]key)"
    text = re.sub(rf"(?im)(--{secret})[ \t]+.*", r"\1=[redacted]", text)
    text = re.sub(rf"(?im)\b({secret})\s*[:=]\s*.*", r"\1=[redacted]", text)
    for user in (os.environ.get("USER"), os.environ.get("USERNAME")):
        if user:
            text = re.sub(rf"(?i)(?<!\w){re.escape(user)}(?!\w)", "[user]", text)
    return text


HEADING = re.compile(r"^ +(?:Running (?:unittests )?(.+?) \((.+)\)|Doc-tests (\S+))\s*$", re.M)
# stderr can land between libtest's summary writes, but never borrow another run's counts.
RESULT_GAP = r"(?:(?!^running \d+ tests?\b|^test result:|^ +(?:Running |Doc-tests ))[\s\S])*?"
RESULT = re.compile(r"^test result: " + RESULT_GAP + r"(ok|FAILED)\b" + RESULT_GAP
                    + r"\. (\d+) passed; (\d+) failed; (\d+) ignored;", re.M)


def crash_evidence(body, rc, serial=False):
    # Cargo can append its error to libtest's unterminated "test name ... ".
    # An ordinary FAILED summary also gets an error, but no abnormal exit.
    summaries = list(RESULT.finditer(body))
    end = summaries[-1].end() if summaries else 0
    status = re.search(r"(?m)^ *process didn't exit successfully: .* \(((?:exit code|signal): .+)\)$", body[end:])
    if summaries and not status and not re.search(r"^running \d+ tests?\b", body[end:], re.M):
        return None
    reason = status[1] if status else f"binary status unavailable (Cargo exit code: {rc})"
    output = body[:end + status.start()] if status else body
    output = output.rsplit("error: test failed", 1)[0].removesuffix("Caused by:\n").strip("\n")
    tail = "\n".join(public(line)[:512] for line in output.splitlines()[-60:])
    unfinished = "no names reported" if summaries else stalled_tests(output, serial)
    return (f"{public(reason)}. Unfinished tests: {unfinished}\n"
            f"Last output:\n{tail or 'no output'}")


def parse_tests(output, expected, custom=(), rc=0, stalls=None):
    """Require a completed harness for every target, including 'running 0 tests'."""
    rows = {}
    headings = list(HEADING.finditer(output))
    for index, match in enumerate(headings):
        path, _, doc = match.groups()
        body = output[match.end():headings[index + 1].start() if index + 1 < len(headings) else None]
        key = "doc:" + doc if doc else next(
            (k for k, src in expected.items() if src and path.replace("\\", "/").endswith(src)), None)
        if key not in expected or key in rows:
            raise ValueError("unexpected or duplicate Cargo test heading")
        counts = RESULT.findall(body)
        totals = [sum(int(c[i]) for c in counts) for i in (1, 2, 3)]
        failures = []
        for name in re.findall(r"^test (.+?) \.\.\. FAILED\s*$", body, re.M):
            block = re.search(r"^---- " + re.escape(name) + r" stdout ----\n(.*?)(?=^---- |^failures:|" + RESULT.pattern + r"|\Z)",
                              body, re.M | re.S)
            panic = block.group(1).strip() if block else "no panic output"
            failures.append(dict(test=name, panic=public(panic)))
        if counts and key not in custom:
            for _ in range(totals[1] - len(failures)):
                failures.append(dict(test="test name unavailable", panic="summary reports a failed test, but its name could not be read"))
        stalled = (stalls or {}).get(match.start())
        crash = None if stalled or doc or key in custom else crash_evidence(body, rc)
        if stalled or crash:
            kind = "stalled" if stalled else "crashed"
            failures.append(dict(kind=kind, test=kind, panic=stalled or crash))
            if not counts:
                totals = [len(re.findall(r"^test .+ \.\.\. " + status, body, re.M))
                          for status in ("ok$", "FAILED$", "ignored")]
        elif doc and not counts and rc:
            error = re.search(r"(?m)^(?:thread .+ panicked|error: test failed|Caused by:)", body)
            if error and not failures:
                failures.append(dict(test="harness", panic=public(body[error.start():].strip())))
                totals[1] = 1
        elif key in custom:
            totals = [len(re.findall(r"^test .+ \.\.\. ok$", body, re.M)), int(bool(rc)), 0]
            if rc:
                scenarios = re.findall(r"^test (\S+)$", body, re.M)
                failures.append(dict(test=scenarios[-1] if scenarios else key, panic=public(body.strip())))
        rows[key] = dict(passed=totals[0], failed=totals[1], ignored=totals[2], failures=failures,
                         ignored_tests=re.findall(r"^test (.+? \.\.\. ignored.*)$", body, re.M),
                         skips=[public(s) for s in re.findall(r"^(?!test ).*?\b(?:skipping |not run: ).+", body, re.M | re.I)],
                         complete=not (stalled or crash) and (bool(counts) or key in custom) and len(failures) == totals[1])
    return rows


def clean_diagnostic(text):
    return re.sub(r"(?m)^[ \t]*(?:Downloading|Downloaded|Updating|Compiling|Checking|"
                  r"Finished|Fetching|Fresh|Locking|Adding|Removing)\b[^\n]*\n?", "", text).strip()


def first_error(run):
    text = clean_diagnostic(run.get("diagnostic", ""))
    error = re.search(r"(?m)^(?:error(?:\[.*?\])?:|fatal:|Diff in ).*", text)
    return error[0] if error else next(iter(text.splitlines()), f"exit {run['exit_code']}")


def free_disk(job):
    paths = [Path(os.environ["CARGO_TARGET_DIR"]), Path.home(), Path(tempfile.gettempdir())]
    free = min(shutil.disk_usage(p).free for p in paths)
    job["minimum_free_bytes"] = min(job.get("minimum_free_bytes", free), free)
    return free


def process_tree(root):
    if os.name == "nt":
        cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
               'Get-CimInstance Win32_Process | ForEach-Object { '
               '"$($_.ProcessId) $($_.ParentProcessId) $($_.CommandLine)" }']
    else:
        cmd = ["ps", "-axww", "-o", "pid=,ppid=,command="]
    output = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=10, text=True, errors="replace")
    children = {}
    for line in output.splitlines():
        fields = line.split(None, 2)
        if len(fields) == 3 and fields[0].isdigit() and fields[1].isdigit():
            children.setdefault(int(fields[1]), []).append((int(fields[0]), fields[2]))
    tree = {}
    pending = [root]
    while pending:
        parent = pending.pop()
        for pid, command in children.get(parent, []):
            if pid != root and pid not in tree:
                tree[pid] = (parent, command)
                pending.append(pid)
    return tree


def stalled_tests(body, serial=False):
    # Libtest prints starts in serial mode and long-running notices in parallel.
    # Exclude captured stdout, including output from successful tests.
    body = re.split(r"(?m)^(?:successes:|failures:|---- )", body, maxsplit=1)[0]
    started = re.findall(r"(?m)^test (\S+)(?: \.\.\..*| has been running for over \d+ seconds)?$", body)
    if serial:
        # With --nocapture a test's own output can separate its name and "ok".
        started = started[-1:]
    done = re.findall(r"(?m)^test (\S+) \.\.\. (?:ok|FAILED|ignored)\b", body)
    return public(", ".join(sorted(set(started) - set(done))))[:2048] or "no names reported"


def sample_stacks(pid, path):
    try:
        subprocess.run(["sample", str(pid), "5", "-file", str(path)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        return path.read_text(errors="replace").split("Binary Images:", 1)[0]
    except (OSError, subprocess.SubprocessError) as exc:
        return f"sample unavailable: {exc}"


def stop_stalled(process, log, size, stalls):
    output = log.read_text(encoding="utf-8", errors="replace")
    headings = list(HEADING.finditer(output))
    if not headings:
        return
    heading = headings[-1]
    if not heading[2] or RESULT.search(output, heading.end()):
        return
    tree = process_tree(process.pid)
    # A harness may itself spawn copies. Only stop the one launched by Cargo
    # (on Windows rustup can put the real cargo.exe below the proxy).
    paths = [os.path.normcase(path) for path in (heading[2], (ROOT / heading[2]).resolve())]
    binary = re.compile(r'^"?(?:' + "|".join(map(re.escape, paths)) + r')"?(?:\s|$)')
    parents = {process.pid}
    if os.name == "nt":
        parents.update(pid for pid, (parent, cmd) in tree.items()
                       if parent == process.pid and re.search(r'(?i)[\\/]cargo\.exe"? ', cmd))
    matches = [pid for pid, (parent, cmd) in tree.items() if parent in parents and binary.match(os.path.normcase(cmd))]
    if len(matches) != 1:
        return
    pid = matches[0]
    tests = stalled_tests(output[heading.end():])
    commands = "\n".join(f"{child} (parent {parent}) {public(cmd)[:512]}" for child, (parent, cmd) in tree.items())
    evidence = (f"No output for {STALL_SECONDS}s. Unfinished tests: {tests}\n"
                f"Cargo PID {process.pid}, stalled PID {pid}\n{commands[:8192]}")
    if sys.platform == "darwin":
        evidence += "\n" + public(sample_stacks(pid, log.with_name(f"sample-{pid}.txt")))[:32768]
    # The harness can finish or resume while we sample it.
    if (process.poll() is None and process_tree(process.pid).get(pid) == tree[pid]
            and log.stat().st_size == size):
        os.kill(pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)
        stalls[heading.start()] = evidence


def execute(command, job, deadline, stalls=None, env=None):
    """Bound the whole process tree and keep raw test output off the public log."""
    # Read snapshots through a separate handle so Cargo's write offset never moves.
    with tempfile.TemporaryDirectory() as folder, (Path(folder) / "output").open("wb") as log:
        path = Path(log.name)
        size, last_write = 0, time.monotonic()
        with subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
                              start_new_session=os.name != "nt") as process:
            while process.poll() is None:
                if free_disk(job) < RESERVE or time.monotonic() >= deadline:
                    job["errors"].append("out of disk" if job["minimum_free_bytes"] < RESERVE else "timed out")
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=True)
                    else:
                        os.killpg(process.pid, signal.SIGKILL)
                    break
                if stalls is not None:
                    current = os.fstat(log.fileno()).st_size
                    if current != size:
                        size, last_write = current, time.monotonic()
                    elif size and time.monotonic() - last_write >= STALL_SECONDS:
                        try:
                            stop_stalled(process, path, size, stalls)
                        except (OSError, subprocess.SubprocessError) as exc:
                            print("Could not inspect test process:", public(str(exc)), flush=True)
                        last_write = time.monotonic()
                try:
                    process.wait(timeout=min(3, STALL_SECONDS, max(0, deadline - time.monotonic())))
                except subprocess.TimeoutExpired:
                    continue
        return process.returncode, path.read_text(encoding="utf-8", errors="replace")


def _remove_once(path, is_dir):
    errors = {}
    if is_dir:
        def onexc(_func, failed, exc):
            if not isinstance(exc, FileNotFoundError):
                errors[Path(failed)] = exc
        try:
            shutil.rmtree(path, onexc=onexc)
        except FileNotFoundError:
            return {}
        except OSError as exc:
            errors[path] = exc
    else:
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            errors[path] = exc
    return errors


def remove_binaries(target, name, output):
    # Cargo 1.100 places harnesses in build/PACKAGE/HASH/out. Older layouts
    # use deps. Never delete a path supplied by the harness outside debug/.
    debug = (target / "debug").resolve()
    items = []
    group = debug / "build" / name
    if group.is_dir() and group.resolve().is_relative_to(debug):
        items.append((group, True))
    for match in HEADING.finditer(output):
        if match[2]:
            path = (ROOT / match[2]).resolve()
            if path.parent == debug / "deps" and re.fullmatch(r".+-[0-9a-f]{16}(\.exe)?", path.name):
                items.append((path, False))
                items.append((path.with_suffix(".pdb"), False))
    deadline = None
    delay = 0.25
    while items:
        pending = []
        errors = {}
        for path, is_dir in items:
            failed = _remove_once(path, is_dir)
            if failed:
                pending.append((path, is_dir))
                errors.update(failed)
        if not pending:
            return
        now = time.monotonic()
        if deadline is None:
            deadline = now + 10
        remaining = deadline - now
        if remaining <= 0:
            leaves = [p for p in errors if not any(q != p and p in q.parents for q in errors)]
            for failed in leaves:
                print(f"Could not delete {public(str(failed))}: {public(str(errors[failed]))}", flush=True)
            return
        time.sleep(min(delay, remaining))
        delay = min(delay * 2, 2.0)
        items = pending


def diagnose_crash(name, feature, key, target, deadline):
    # Select through Cargo so the harness has its package directory and library
    # paths even if batch cleanup removed the executable. Never run a logged path.
    kind, binary = key.split(":", 1)
    cmd = ["cargo", "test", "--locked", "-p", name]
    if feature != "default":
        cmd.append("--no-default-features")
    cmd += ["--" + kind] if kind == "lib" else ["--" + kind, binary]
    cmd += ["--", "--nocapture", "--test-threads=1"]
    deadline = min(deadline, time.monotonic() + 180)
    probe = dict(errors=[])
    passed = attempts = 0
    outcome = "did not reproduce"
    output = ""
    try:
        for _ in range(20):
            if time.monotonic() >= deadline:
                outcome = "timed out"
                break
            attempts += 1
            rc, output = execute(cmd, probe, deadline, env=dict(os.environ, RUST_BACKTRACE="1"))
            if probe["errors"]:
                outcome = probe["errors"][0]
                break
            heading = HEADING.search(output)
            if not heading:
                outcome = f"binary did not run (Cargo exit code: {rc})"
                break
            crash = crash_evidence(output[heading.end():], rc, serial=True)
            if crash:
                outcome = "crashed again\n" + crash
                break
            passed += int(rc == 0)
    except (OSError, subprocess.SubprocessError) as exc:
        outcome = public(str(exc))
    finally:
        remove_binaries(target, name, output)
    return f"\nDiagnostic runs: {passed} passed out of {attempts}, {outcome}"


def run_job():
    data = read(DATA / "plan.json")
    key = os.environ["JOB_ID"]
    job = data["jobs"][key]
    target = Path(os.environ["CARGO_TARGET_DIR"])
    target.mkdir(exist_ok=True)
    start = time.monotonic()
    result = dict(job=key, yard_ref=data["yard_ref"], errors=[], runs=[], finished=False)
    path = DATA / (key + ".json")
    try:
        if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip() != data["yard_ref"]:
            raise ValueError("wrong YARD checkout")
        steps = list(commands(data, job))
        crashes = []
        for index, (cmd, name, feature, expected) in enumerate(steps):
            if free_disk(result) < RESERVE:
                result["errors"].append("out of disk")
                break
            print(" ".join(cmd[:6]), feature, len(expected), "targets", flush=True)
            began = time.monotonic()
            stalls = {}
            rc, output = execute(cmd, result, start + 85 * 60, stalls if name else None)
            run = dict(command=cmd, package=name, features=feature, exit_code=rc,
                       seconds=round(time.monotonic() - began, 3))
            result["runs"].append(run)
            free_disk(result)
            if name:
                try:
                    run["targets"] = parse_tests(output, expected, data["custom"][name], rc, stalls)
                    crashes.extend((feature, target_key, failure) for target_key, row in run["targets"].items()
                                   for failure in row["failures"] if failure.get("kind") == "crashed")
                except ValueError as exc:
                    run["targets"] = {}
                    run["parse_error"] = str(exc)
                remove_binaries(target, name, output)
            if rc and re.search("no space left|disk full|not enough space on the disk|os error 112", output, re.I):
                result["errors"].append("out of disk")
            # Keep compiler output, including warnings on successful commands.
            # Successful test stdout can contain private data.
            diagnostic = output
            if name:
                heading = HEADING.search(output)
                if heading:
                    diagnostic = output[:heading.start()] + "\n" + "\n".join(
                        s for s in output[heading.start():].splitlines()
                        if s.startswith(("error:", "Caused by:", "  process didn't")))
            if rc or re.search(r"(?m)^warning(?:\[.*?\])?:", diagnostic):
                run["diagnostic"] = clean_diagnostic(public(diagnostic))
            if not rc and cmd[1] == "build":
                binary = target / "debug" / "yard"
                if not os.access(binary, os.X_OK):
                    raise ValueError("missing executable")
                with tarfile.open("yard-" + data["yard_ref"] + ".tar", "w") as archive:
                    archive.add(binary, arcname="yard")
            result["seconds"] = round(time.monotonic() - start, 1)
            write(path, result)
            if result["errors"]:
                break
            if crashes and (index + 1 == len(steps) or steps[index + 1][1] != name):
                for variant, target_key, failure in crashes:
                    failure["panic"] += diagnose_crash(name, variant, target_key, target, start + 85 * 60)
                    write(path, result)
                crashes.clear()
        result["finished"] = True
    finally:
        result["seconds"] = round(time.monotonic() - start, 1)
        write(path, result)
    return bool(job_errors(data, key, result))


def job_errors(data, key, result):
    if not result:
        return ["missing job artifact"]
    errors = list(result["errors"])
    if result["job"] != key or result["yard_ref"] != data["yard_ref"] or not result["finished"]:
        errors.append("wrong or incomplete job")
    if result.get("minimum_free_bytes") is None:
        errors.append("missing disk measurement")
    expected = list(commands(data, data["jobs"][key]))
    if len(result["runs"]) != len(expected):
        errors.append("incomplete command list")
    for run, (cmd, name, feature, ts) in zip(result["runs"], expected):
        if (run["command"], run["package"], run["features"]) != (cmd, name, feature):
            errors.append("unexpected command")
        if run.get("parse_error"):
            errors.append(run["parse_error"])
        if run["exit_code"]:
            errors.append(f"{' '.join(cmd[:6])} {feature} exited {run['exit_code']}")
        actual = run.get("targets", {})
        if set(ts) != set(actual) or any(not t["complete"] or t["failed"] for t in actual.values()):
            errors.append(f"missing, failed or incomplete targets for {name} {feature}")
    return errors


def counts(expected, run, passed, failed, ignored=0):
    return dict(expected=expected, run=run, passed=passed, failed=failed, ignored=ignored)


def aggregate(data, results, statuses, problems):
    report = dict(yard_ref=data["yard_ref"], mode=data["mode"], errors=problems, systems={},
                  jobs={}, failures=[], stages=[], diagnostics=[], skips=[], ignored=[], inventory=data["inventory"])
    command_errors = {}
    if statuses is None:
        report["errors"].append("GitHub job conclusions unavailable")
    for system in data["systems"]:
        jobs = {k: j for k, j in data["jobs"].items() if j["system"] == system}
        packages = {}
        stats = Counter()
        for key, job in jobs.items():
            result = results.get(key, {})
            errors = job_errors(data, key, result)
            attempts = []
            for label in (key, key + " retry 1", key + " retry 2"):
                if statuses is not None and label in statuses:
                    s = statuses[label]
                    attempts.append(dict(name=label, runner=s.get("labels", []), conclusion=s["conclusion"],
                                         unassigned=unassigned(s)))
            if any(not a["unassigned"] for a in attempts[:-1]):
                errors.append("unexpected retry of an assigned job")
            status = statuses[attempts[-1]["name"]] if attempts else {}
            conclusion = status.get("conclusion")
            if statuses is not None and conclusion != "success":
                errors.append(conclusion or status.get("status") or "missing GitHub job")
            if errors:
                report["errors"].append(f"{key} — " + ", ".join(dict.fromkeys(errors)))
            seconds = result.get("seconds")
            if status.get("started_at") and status.get("completed_at") and not status["completed_at"].startswith("0001-"):
                seconds = (datetime.fromisoformat(status["completed_at"].replace("Z", "+00:00")) -
                           datetime.fromisoformat(status["started_at"].replace("Z", "+00:00"))).total_seconds()
            report["jobs"][key] = {**job, **result, "errors": errors, "seconds": seconds,
                                   "conclusion": conclusion, "attempts": attempts,
                                   "minimum_free_bytes": result.get("minimum_free_bytes")}
            stats["jobs_run"] += int(bool(result.get("runs")))
            stats["jobs_failed"] += int(bool(errors))
            for run in result.get("runs", []):
                name, feature = run["package"], run["features"]
                if run.get("diagnostic"):
                    run["diagnostic"] = clean_diagnostic(run["diagnostic"])
                    report["diagnostics"].append(dict(job=key, command=run["command"], text=run["diagnostic"]))
                if run["exit_code"]:
                    messages = diagnostic_errors(run) if run["command"][:2] == ["cargo", "clippy"] else [first_error(run)]
                    for message in messages:
                        group = command_errors.setdefault(message, set())
                        group.add(f"{system} {name or ' '.join(run['command'])}")
                if not name:
                    continue
                coverage = packages.setdefault(name, set())
                if run["exit_code"] == 0:
                    coverage.add((feature, None))
                for target, row in run.get("targets", {}).items():
                    ctx = dict(system=system, package=name, features=feature, target=target)
                    stats["targets_run"] += 1
                    passed = row["complete"] and not row["failed"]
                    ignored = bool(row["ignored"]) and not row["passed"] and passed
                    stats["targets_passed"] += int(passed and not ignored)
                    stats["targets_failed"] += int(not passed)
                    stats["targets_ignored"] += int(ignored)
                    if passed and not run["exit_code"]:
                        coverage.add((feature, target))
                    for field in ("passed", "failed", "ignored"):
                        stats[field] += row[field]
                    for ignored_test in row["ignored_tests"]:
                        report["ignored"].append(dict(**ctx, test=ignored_test))
                    for skip in row["skips"]:
                        report["skips"].append(dict(**ctx, reason=skip))
                    for failure in row["failures"]:
                        report["failures"].append(dict(**ctx, **failure))
                        if name == "yard" and target == "test:stages" and failure["test"] == "what_is_outside_dev_is_in_production":
                            files = re.findall(r"(?m)^\s*rule 8: [^:]+: (.+?) (?:fingerprint differs|is (?:new|gone|outside))",
                                               failure["panic"])
                            report["stages"].append(dict(**ctx, files=files))
        if system == "macos" and any(report["jobs"][k]["attempts"] and
                                     report["jobs"][k]["attempts"][-1]["unassigned"] for k in jobs):
            report["errors"].append("macOS not checked")
            report["capacity_failure"] = "macOS not checked"
        inventory = data["inventory"]
        variants = len(data["features"])
        passed = sum(len(packages.get(p, ())) == (len(ts) + 1) * variants for p, ts in inventory.items())
        if passed != len(inventory) and not stats["jobs_failed"]:
            report["errors"].append(f"{system} has incomplete package coverage")
        report["systems"][system] = dict(
            jobs=counts(len(jobs), stats["jobs_run"], len(jobs)-stats["jobs_failed"], stats["jobs_failed"]),
            packages=counts(len(inventory), len(packages), passed, len(packages)-passed),
            targets=counts(sum(map(len, inventory.values())) * variants, stats["targets_run"],
                           stats["targets_passed"], stats["targets_failed"], stats["targets_ignored"]),
            tests={f: stats[f] for f in ("passed", "failed", "ignored")})
    report["command_errors"] = {error: sorted(hits) for error, hits in command_errors.items()}
    report["passed"] = bool(data["systems"]) and not report["errors"]
    return report


def grouped_tests(report):
    groups = {}
    for row in report["failures"]:
        key = (row["package"], row["target"], row["test"])
        panic = row["panic"]
        if row.get("kind") != "crashed":
            panic = re.sub(r"(?s)^.*?(?=thread '[^\n]+' (?:\(\d+\) )?panicked at )", "", panic, count=1)
            panic = clean_diagnostic(re.sub(r" \(\d+\) panicked at ", " panicked at ", panic))
        groups.setdefault(key, {}).setdefault(panic, set()).add((row["system"], row["features"]))
    return groups


def job_problems(job):
    """Do not list a command's exit status again beside its actual errors."""
    failed = any(run["exit_code"] for run in job.get("runs", []))
    for error in dict.fromkeys(job["errors"]):
        if failed and (error == "failure" or error.startswith(("cargo ", "missing, failed or incomplete"))):
            continue
        yield error


def summary(report):
    lines = ["# YARD checks " + ("passed" if report["passed"] else "failed"),
             f"Commit {report['yard_ref']} ({report['mode']})", "",
             "Jobs, packages and targets show run/expected followed by passed, failed and ignored.", "",
             "|System|Jobs|Packages|Targets|Tests passed|Failed|Ignored|",
             "|---|---|---|---|---|---|---|"]
    for system, values in report["systems"].items():
        coverage = [f"{v['run']}/{v['expected']} ({v['passed']}, {v['failed']}, {v['ignored']})"
                    for v in (values["jobs"], values["packages"], values["targets"])]
        lines.append("|".join([system, *coverage, *map(str, values["tests"].values())]))
    lines += ["", "|Job|Result|Minutes|Minimum free GiB|", "|---|---|---|---|"]
    for key, job in report["jobs"].items():
        minutes = "-" if job["seconds"] is None else round(job["seconds"]/60, 1)
        free = "-" if job["minimum_free_bytes"] is None else round(job["minimum_free_bytes"]/1024**3, 2)
        attempts = job.get("attempts", [])
        if len(attempts) > 1:
            retries = len(attempts) - 1
            key += f" (requeued {retries} time{'s' if retries > 1 else ''})"
        lines.append(f"{key}|{'FAIL' if job['errors'] else 'pass'}|{minutes}|{free}")
    lines.append("")
    for problem in report["errors"]:
        if " — " not in problem:
            lines.append("- " + html.escape(problem))
    for key, job in report["jobs"].items():
        details = list(job_problems(job))
        if details:
            lines.append("- " + html.escape(key + " — " + ", ".join(details)))
    for error, hits in report.get("command_errors", {}).items():
        lines.append("- <code>" + html.escape(error) + "</code> — " + html.escape(", ".join(hits)))
    for stage in report["stages"]:
        lines.append(f"- **Production stamp refused** {stage['system']} {stage['features']} " +
                     html.escape(", ".join(stage["files"])))
    for key, messages in grouped_tests(report).items():
        lines.append("\n### " + html.escape(" / ".join(key)))
        for panic, contexts in messages.items():
            lines.append(", ".join(f"{system} ({feature})" for system, feature in sorted(contexts)))
            lines.append("<pre>" + html.escape(panic) + "</pre>")
    for skip in report["skips"]:
        lines.append("- " + html.escape(" ".join(skip.values())))
    if report["ignored"]:
        lines += ["", "<details><summary>Ignored tests and reasons</summary>", "<pre>"]
        lines.extend(html.escape(" ".join(row.values())) for row in report["ignored"])
        lines += ["</pre></details>", ""]
    if report["diagnostics"]:
        lines.append("\n<details><summary>Command diagnostics</summary>")
        seen = set()
        for diagnostic in report["diagnostics"]:
            text = diagnostic["text"]
            if text and text not in seen:
                seen.add(text)
                lines.append("<pre>" + html.escape(text) + "</pre>")
        lines.append("</details>")
    return "\n".join(lines) + "\n"


def collect(folder, statuses, problems, ref, mode):
    blank = dict(yard_ref=ref if re.fullmatch("[0-9a-fA-F]{40}", ref) else "invalid",
                 mode=mode if mode in FEATURES else "invalid", systems=[], jobs={}, inventory={})
    try:
        data = read(folder / "plan.json")
        if data["yard_ref"] != ref.lower() or data["mode"] != mode:
            raise ValueError("plan mismatch")
    except (OSError, ValueError, KeyError):
        problems.append("missing or invalid plan")
        data = blank
    results = {}
    for key in data["jobs"]:
        try:
            result = read(folder / (key + ".json"))
            job_errors(data, key, result)
            results[key] = result
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # aggregate marks an absent or unusable result as a failed job
    return aggregate(data, results, statuses, problems)


def publish():
    e = os.environ
    problems = [f"{k} ended with {e[k]}" for k in ("PLANNING", "DOWNLOAD") if e[k] != "success"]
    statuses = github_jobs()
    report = collect(DATA, statuses, problems, e["YARD_REF"], e["MODE"])
    write(Path("report.json"), report)
    page = summary(report)
    Path("summary.txt").write_text(page, encoding="utf-8")
    with open(e["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        if len(page.encode()) > 990_000:
            page = page[:200_000] + "\n\nFull diagnostics in the report artifact.\n"
        f.write(page)
    return not report["passed"]


def diagnostic_errors(run):
    """Compare all independent compiler/lint errors, excluding Cargo's rollups."""
    text = clean_diagnostic(run.get("diagnostic", ""))
    errors = re.findall(r"(?m)^(?:error(?:\[.*?\])?: (?!could not compile|aborting due to)|fatal: |Diff in ).*", text)
    return errors or [first_error(run)]


def failure_index(report):
    """Use package and target identities, not shard numbers, for comparisons."""
    failures, checked = set(), set()
    for key, job in report["jobs"].items():
        system = job["system"]
        for error in job_problems(job):
            failures.add((system, "job", key, error))
        for run in job.get("runs", []):
            package, feature = run["package"], run["features"]
            # Keep the same check identity when comparing with runs before --keep-going.
            cmd = run["command"]
            if cmd[:2] == ["cargo", "clippy"]:
                cmd = [arg for arg in cmd if arg != "--keep-going"]
            command = (system, "command", package or " ".join(cmd), feature)
            rows = run.get("targets", {})
            checked.add(command)
            if run["exit_code"] and not any(t["failures"] for t in rows.values()):
                failures.update((*command, error) for error in diagnostic_errors(run))
            for target, row in rows.items():
                suite = (system, "test", package, feature, target)
                if row["complete"]:
                    checked.add(suite)
                for failure in row["failures"]:
                    failures.add((*suite, failure["test"]))
        if job.get("runs"):
            checked.add((system, "job", key))
    for problem in report["errors"]:
        if " — " not in problem and not problem.startswith("CHECKS ended"):
            failures.add(("report", problem))
    checked.add(("report",))
    return failures, checked


def compare_reports(before, after):
    old, _ = failure_index(before)
    new, checked = failure_index(after)
    gone = {f for f in old - new if f[:-1] in checked}
    return {"New failures": sorted(new - old), "Gone failures": sorted(gone),
            "Not rechecked": sorted(old - new - gone)}


def workflow_passed(info, report):
    if not report["passed"]:
        return False
    if info["conclusion"] == "success":
        return True
    # GitHub can keep the original cancellation on the run after recovery.
    # Accept it only if every non-success was a proven unassigned attempt.
    recovered = {a["name"] for j in report["jobs"].values() for a in j.get("attempts", [])[:-1]
                 if a["unassigned"]}
    failed = {j["name"] for j in info.get("jobs", []) if j["conclusion"] not in ("success", "skipped")}
    return bool(recovered) and failed == recovered and any(
        j["name"] == "report" and j["conclusion"] == "success" for j in info["jobs"])


def lead():
    parser = argparse.ArgumentParser(prog="yard-checks.sh")
    parser.add_argument("mode", choices=FEATURES)
    parser.add_argument("commit")
    parser.add_argument("packages", nargs="*")
    parser.add_argument("--out", type=Path, default=Path("yard-checks"))
    parser.add_argument("--app", action="store_true")
    parser.add_argument("--against", type=Path, metavar="REPORT")
    parser.add_argument("--systems", default=",".join(RUNNERS))
    args = parser.parse_intermixed_args(sys.argv[2:])
    systems = args.systems.replace(",", " ").split()
    validate(args.commit, args.mode, args.packages, systems)
    if args.app and "macos" not in systems:
        parser.error("--app requires macos")
    baseline = read(args.against) if args.against else None
    ref = args.commit.lower()
    payload = dict(ref="main", inputs=dict(yard_ref=ref, mode=args.mode,
                                           packages=" ".join(args.packages), systems=",".join(systems)))
    args.out.mkdir(parents=True, exist_ok=True)
    # GitHub's 2026-03-10 dispatch response identifies this exact request, even
    # if another operator starts an identical check in the same second.
    response = subprocess.check_output(
        ["gh", "api", "--method", "POST", "-H", "X-GitHub-Api-Version: 2026-03-10",
         f"repos/{REPO}/actions/workflows/yard-checks.yml/dispatches", "--input", "-"],
        input=json.dumps(payload), text=True)
    run = str(int(json.loads(response)["workflow_run_id"]))
    print(f"https://github.com/{REPO}/actions/runs/{run}", flush=True)
    while True:
        info = json.loads(subprocess.check_output(["gh", "run", "view", run, "--repo", REPO,
                                                  "--json", "status,conclusion,jobs"]))
        if info["status"] == "completed":
            break
        time.sleep(20)
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        download = ["gh", "run", "download", run, "--repo", REPO, "--dir", tmp]
        if subprocess.run(download + ["--name", "yard-report"]).returncode:
            # A force-cancel can prevent even an always() reporting job from starting.
            subprocess.run(download + ["--pattern", "yard-result-*"])
            folder = Path(tmp)
            for file in folder.glob("yard-result-*/*.json"):
                file.replace(folder / file.name)
            statuses = {j["name"]: dict(conclusion=j["conclusion"], started_at=j["startedAt"],
                                         completed_at=j["completedAt"]) for j in info["jobs"]}
            report = collect(folder, statuses, ["report artifact missing"], ref, args.mode)
            write(folder / "report.json", report)
            (folder / "summary.txt").write_text(summary(report), encoding="utf-8")
        for name in ("report.json", "summary.txt"):
            (Path(tmp) / name).replace(args.out / name)
        report = read(args.out / "report.json")
        print(summary(report).split("\n\n|Job|")[0])
        for stage in report["stages"]:
            print("Production stamp refused", stage["system"], stage["features"], *stage["files"])
        print("Workflow", info["conclusion"], "— report", args.out / "report.json")
        if baseline is not None:
            for label, items in compare_reports(baseline, report).items():
                print(label, len(items))
                if label != "Not rechecked":
                    for item in items:
                        print("  " + " ".join(item))
        if args.app:
            artifact = "yard-" + ref
            subprocess.run(download + ["--name", artifact], check=True)
            (Path(tmp) / (artifact + ".tar")).replace(args.out / (artifact + ".tar"))
    return not (workflow_passed(info, report) and
                report["yard_ref"] == ref and report["mode"] == args.mode)


if __name__ == "__main__":
    actions = {"plan": create_plan, "run": run_job, "report": publish, "lead": lead, "watch": watch}
    try:
        if sys.argv[1] == "validate":
            inputs()
        else:
            sys.exit(actions[sys.argv[1]]())
    except (ValueError, subprocess.CalledProcessError, OSError) as exc:
        sys.exit(public(str(exc)))
