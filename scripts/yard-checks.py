"""Plan, execute and reconcile the manual YARD checks. Python standard library only."""

import argparse
from collections import Counter
from datetime import datetime
import html
import json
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
# Three lint jobs, one Mac build and 14 test jobs. Leave two slots to desktop tours.
SHARDS = {"macos": 3, "linux": 5, "windows": 6}
# Disk probe 52947127687. Cold yard_ui build plus setup, rounded to minutes.
# This includes some linking, so treat the sum with local timings as a budget.
COLD_MINUTES = {"macos": 8, "linux": 8, "windows": 13}
# macOS had 43.87 GiB before Cargo and stopped at 42.52 GiB of target data.
# Linux started at 84.83 GiB and used 48.70 GiB for both large suites.
# Allow 128 MiB per linked binary, above Linux's 28.97 GiB / 299 increment.
BATCH = {"macos": 64, "linux": 120, "windows": 32}
RESERVE = 1024**3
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


def minutes(package, inventory, mode):
    # c4-lists-checks/progress.log and packages.txt. Shell 14m/299, UI 11m/232
    # over both passes. Account for the slower app, settings and tooling suites.
    n = sum(k.startswith("test:") for k in inventory)
    baseline = 0.05 + n * 0.023
    measured = {"yard": (8, 2, 121), "yard_app": (3, 2, 48),
                "settings_editor": (2, 2, 41), "xtask": (3, 0.5, 56)}
    if package in measured:
        default, bare, old = measured[package]
        return (default + (bare if mode == "full" else 0)) * max(1, n / old)
    return baseline * len(FEATURES[mode])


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
    costs = {p: minutes(p, ts, mode) for p, ts in inventory.items()}
    jobs = {}
    for system in systems:
        def add(key, kind, names, estimate):
            jobs[f"{system}-{key}"] = dict(system=system, kind=kind, packages=names,
                                           minutes=round(estimate + COLD_MINUTES[system], 1))

        add("lint", "lint", [], 3)
        if system == "macos":
            add("app", "app", [], 1)
        groups = [[] for _ in range(min(SHARDS[system], len(inventory)))]
        loads = [0.0] * len(groups)
        for name in sorted(costs, key=lambda p: (-costs[p], p)):
            slot = loads.index(min(loads))
            groups[slot].append(name)
            loads[slot] += costs[name]
        for i, group in enumerate(groups):
            add(f"test-{i+1}", "test", group, loads[i])
    return dict(yard_ref=ref.lower(), mode=mode, systems=systems,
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
    matrix = [{"id": key, "runner": RUNNERS[j["system"]], "kind": j["kind"]}
              for key, j in data["jobs"].items()]
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        print("matrix=" + json.dumps({"include": matrix}), file=f)


def commands(data, job):
    if job["kind"] == "lint":
        if job["system"] == "linux":
            yield ["cargo", "fmt", "--all", "--check"], "", "", {}
        yield ["cargo", "clippy", "--workspace", "--all-targets", "--", "-D", "warnings"], "", "", {}
        yield ["cargo", "clippy", "--workspace", "--lib", "--bins", "--", "-D",
               "clippy::disallowed_methods"], "", "", {}
        yield ["cargo", "check", "-p", "yard", "--no-default-features"], "", "", {}
    elif job["kind"] == "app":
        yield ["cargo", "build", "--locked", "-p", "yard"], "", "", {}
    for name in job["packages"]:
        ts = data["inventory"][name]
        custom = data["custom"][name]
        tests = [k for k in ts if k.startswith("test:") and k not in custom]
        limit = BATCH[job["system"]]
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
            text = text.replace(path, "~")
    text = re.sub(r"(?i)(?:github_pat_|gh[pousr]_)[\w-]+|https?://[^/\s@]+@", "[redacted]", text)
    return re.sub(r"(?im)\b((?:[\w-]+[_-])?(?:token|password|secret|authorization|api[_-]key))\s*[:=]\s*.*",
                  r"\1=[redacted]", text)


HEADING = re.compile(r"^ +(?:Running (?:unittests )?(.+?) \((.+)\)|Doc-tests (\S+))\s*$", re.M)
RESULT = re.compile(r"^test result: (ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored;", re.M)


def parse_tests(output, expected, custom=(), rc=0):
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
            block = re.search(r"^---- " + re.escape(name) + r" stdout ----\n(.*?)(?=^---- |^failures:|^test result:|\Z)",
                              body, re.M | re.S)
            panic = block.group(1).strip() if block else "no panic output"
            failures.append(dict(test=name, panic=public(panic)))
        if not counts and key not in custom and rc:
            crash = re.search(r"(?m)^(?:thread .+ panicked|error: test failed|Caused by:)", body)
            if crash and not failures:
                failures.append(dict(test="harness", panic=public(body[crash.start():].strip())))
                totals[1] = 1
        if key in custom:
            totals = [len(re.findall(r"^test .+ \.\.\. ok$", body, re.M)), int(bool(rc)), 0]
            if rc:
                scenarios = re.findall(r"^test (\S+)$", body, re.M)
                failures.append(dict(test=scenarios[-1] if scenarios else key, panic=public(body.strip())))
        rows[key] = dict(passed=totals[0], failed=totals[1], ignored=totals[2], failures=failures,
                         ignored_tests=re.findall(r"^test (.+? \.\.\. ignored.*)$", body, re.M),
                         skips=[public(s) for s in re.findall(r"^(?!test ).*?\b(?:skipping |not run: ).+", body, re.M | re.I)],
                         complete=(bool(counts) or key in custom) and len(failures) == totals[1])
    return rows


def free_disk(job):
    paths = [Path(os.environ["CARGO_TARGET_DIR"]), Path.home(), Path(tempfile.gettempdir())]
    free = min(shutil.disk_usage(p).free for p in paths)
    job["minimum_free_bytes"] = min(job.get("minimum_free_bytes", free), free)
    return free


def execute(command, job, deadline):
    """Bound the whole process tree and keep raw test output off the public log."""
    with tempfile.TemporaryFile() as log:
        with subprocess.Popen(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                              start_new_session=os.name != "nt") as process:
            while process.poll() is None:
                if free_disk(job) < RESERVE or time.monotonic() >= deadline:
                    job["errors"].append("out of disk" if job["minimum_free_bytes"] < RESERVE else "timed out")
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=True)
                    else:
                        os.killpg(process.pid, signal.SIGKILL)
                    break
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    continue
        log.seek(0)
        return process.returncode, log.read().decode("utf-8", "replace").replace("\r\n", "\n")


def remove_binaries(target, name, output):
    # Cargo 1.100 places harnesses in build/PACKAGE/HASH/out. Older layouts
    # use deps. Never delete a path supplied by the harness outside debug/.
    debug = (target / "debug").resolve()
    group = debug / "build" / name
    if group.is_dir() and group.resolve().is_relative_to(debug):
        shutil.rmtree(group)
    for match in HEADING.finditer(output):
        if match[2]:
            path = (ROOT / match[2]).resolve()
            if path.parent == debug / "deps" and re.fullmatch(r".+-[0-9a-f]{16}(\.exe)?", path.name):
                path.unlink(missing_ok=True)
                path.with_suffix(".pdb").unlink(missing_ok=True)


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
        for cmd, name, feature, expected in commands(data, job):
            if free_disk(result) < RESERVE:
                result["errors"].append("out of disk")
                break
            print(" ".join(cmd[:6]), feature, len(expected), "targets", flush=True)
            rc, output = execute(cmd, result, start + 85 * 60)
            run = dict(command=cmd, package=name, features=feature, exit_code=rc)
            result["runs"].append(run)
            free_disk(result)
            if name:
                remove_binaries(target, name, output)
                try:
                    run["targets"] = parse_tests(output, expected, data["custom"][name], rc)
                except ValueError as exc:
                    run["parse_error"] = str(exc)
            if rc:
                if re.search("no space left|disk full|not enough space on the disk|os error 112", output, re.I):
                    result["errors"].append("out of disk")
                # Keep the full lint/fmt diagnostics. For test failures keep
                # compiler errors or crashes here and individual panics above.
                if name:
                    output = re.split(r"^ +(?:Running |Doc-tests )", output, maxsplit=1, flags=re.M)[0] + "\n" + "\n".join(
                        s for s in output.splitlines() if s.startswith(("error:", "Caused by:", "  process didn't")))
                run["diagnostic"] = public(output.strip())
            elif job["kind"] == "app":
                binary = target / "debug" / "yard"
                if not os.access(binary, os.X_OK):
                    raise ValueError("missing executable")
                with tarfile.open("yard-" + data["yard_ref"] + ".tar", "w") as archive:
                    archive.add(binary, arcname="yard")
            result["seconds"] = round(time.monotonic() - start, 1)
            write(path, result)
            if result["errors"]:
                break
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
    for system in data["systems"]:
        jobs = {k: j for k, j in data["jobs"].items() if j["system"] == system}
        packages = {}
        stats = Counter()
        for key, job in jobs.items():
            result = results.get(key, {})
            errors = job_errors(data, key, result)
            status = statuses.get(key, {})
            conclusion = status.get("conclusion")
            if conclusion != "success":
                errors.append(conclusion or "missing GitHub job")
            if errors:
                report["errors"].append(f"{key} — " + ", ".join(errors))
            seconds = result.get("seconds")
            if status.get("started_at") and status.get("completed_at") and not status["completed_at"].startswith("0001-"):
                seconds = (datetime.fromisoformat(status["completed_at"].replace("Z", "+00:00")) -
                           datetime.fromisoformat(status["started_at"].replace("Z", "+00:00"))).total_seconds()
            report["jobs"][key] = {**job, **result, "errors": errors, "seconds": seconds,
                                   "conclusion": conclusion, "minimum_free_bytes": result.get("minimum_free_bytes")}
            stats["jobs_run"] += int(bool(result.get("runs")))
            stats["jobs_failed"] += int(bool(errors))
            for run in result.get("runs", []):
                name, feature = run["package"], run["features"]
                if run.get("diagnostic"):
                    report["diagnostics"].append(dict(job=key, command=run["command"], text=run["diagnostic"]))
                if not name:
                    continue
                coverage = packages.setdefault(name, set())
                if run["exit_code"] == 0:
                    coverage.add((feature, None))
                for target, row in run["targets"].items():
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
    report["passed"] = bool(data["systems"]) and not report["errors"]
    return report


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
        lines.append(f"{key}|{'FAIL' if job['errors'] else 'pass'}|{minutes}|{free}")
    lines.append("")
    for problem in report["errors"]:
        lines.append("- " + html.escape(problem))
    for stage in report["stages"]:
        lines.append(f"- **Production stamp refused** {stage['system']} {stage['features']} " +
                     html.escape(", ".join(stage["files"])))
    for failure in report["failures"]:
        lines.append("<pre>" + html.escape(" ".join(failure.values())) + "</pre>")
    for skip in report["skips"]:
        lines.append("- " + html.escape(" ".join(skip.values())))
    if report["ignored"]:
        lines += ["", "<details><summary>Ignored tests and reasons</summary>", "<pre>"]
        lines.extend(html.escape(" ".join(row.values())) for row in report["ignored"])
        lines += ["</pre></details>", ""]
    for diagnostic in report["diagnostics"]:
        lines.append(f"<pre>{diagnostic['job']} " + html.escape(" ".join(diagnostic["command"]) +
                     "\n" + diagnostic["text"]) + "</pre>")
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
            problems.append(f"{key} has no readable result")
    return aggregate(data, results, statuses, problems)


def publish():
    e = os.environ
    problems = [f"{k} ended with {e[k]}" for k in ("PLANNING", "CHECKS", "DOWNLOAD") if e[k] != "success"]
    # Public jobs API, without expanding the token's contents:read permissions.
    url = (f"https://api.github.com/repos/{REPO}/actions/runs/{e['GITHUB_RUN_ID']}"
           f"/attempts/{e['GITHUB_RUN_ATTEMPT']}/jobs?per_page=100")
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            statuses = {j["name"]: j for j in json.load(response)["jobs"]}
    except (OSError, ValueError, KeyError):
        statuses = {}
        problems.append("GitHub job conclusions unavailable")
    report = collect(DATA, statuses, problems, e["YARD_REF"], e["MODE"])
    write(Path("report.json"), report)
    page = summary(report)
    Path("summary.txt").write_text(page, encoding="utf-8")
    with open(e["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        if len(page.encode()) > 990_000:
            page = page[:200_000] + "\n\nFull diagnostics in the report artifact.\n"
        f.write(page)
    return not report["passed"]


def lead():
    parser = argparse.ArgumentParser(prog="yard-checks.sh")
    parser.add_argument("mode", choices=FEATURES)
    parser.add_argument("commit")
    parser.add_argument("packages", nargs="*")
    parser.add_argument("--out", type=Path, default=Path("yard-checks"))
    parser.add_argument("--app", action="store_true")
    parser.add_argument("--systems", default=",".join(RUNNERS))
    args = parser.parse_intermixed_args(sys.argv[2:])
    systems = args.systems.replace(",", " ").split()
    validate(args.commit, args.mode, args.packages, systems)
    if args.app and "macos" not in systems:
        parser.error("--app requires macos")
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
        if args.app:
            artifact = "yard-" + ref
            subprocess.run(download + ["--name", artifact], check=True)
            (Path(tmp) / (artifact + ".tar")).replace(args.out / (artifact + ".tar"))
    return not (info["conclusion"] == "success" and report["passed"] and
                report["yard_ref"] == ref and report["mode"] == args.mode)


if __name__ == "__main__":
    actions = {"plan": create_plan, "run": run_job, "report": publish, "lead": lead}
    try:
        if sys.argv[1] == "validate":
            inputs()
        else:
            sys.exit(actions[sys.argv[1]]())
    except (ValueError, subprocess.CalledProcessError, OSError) as exc:
        sys.exit(public(str(exc)))
