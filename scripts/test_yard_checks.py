"""Offline checks. No Rust compilation, GitHub credentials or network needed."""

from collections import Counter
from copy import deepcopy
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("checks", Path(__file__).with_name("yard-checks.py"))
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)
SHA = "a" * 40
HEADING = "     Running tests/stages.rs (target/debug/deps/stages-123)\n"
ABORT = """error: test failed, to rerun pass `-p yard --test stages`

Caused by:
  process didn't exit successfully: `stages.exe --show-output` (exit code: 0xc0000409, STATUS_STACK_BUFFER_OVERRUN)
"""
SIGNAL = """error: test failed, to rerun pass `-p yard --test stages`

Caused by:
  process didn't exit successfully: `stages --show-output` (signal: 6, SIGABRT: process abort signal)
"""
EMPTY = "\nrunning 0 tests\n\ntest result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out;\n"
STAGES = """     Running tests/stages.rs (target/debug/deps/stages-123)
running 2 tests
test what_is_outside_dev_is_in_production ... FAILED
test other ... ignored, needs desktop

failures:

---- what_is_outside_dev_is_in_production stdout ----
thread 'what_is_outside_dev_is_in_production' panicked at app/yard/tests/stages.rs:252:
production code is not as the user approved it.
  rule 8: yard_ui/foo: crates/yard_ui/src/foo.rs fingerprint differs
  rule 8: yard_ui/bar: crates/yard_ui/src/bar.rs is gone

failures:
    what_is_outside_dev_is_in_production

test result: FAILED. 0 passed; 1 failed; 1 ignored; 0 measured; 0 filtered out;
"""
SPLIT_SUMMARY = """running 1 test
test product_log_env_wins_over_ci ... ok

successes:

successes:
    product_log_env_wins_over_ci

test result: ok   0.000s run-start sample 9.9.9 com.example.sample (linux). 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
; finished in 0.00s

   0.000s ▶ [app-startup]
   0.000s INFO  [app-startup] sample 9.9.9 (com.example.sample) starting
   0.001s run-end
"""


class Checks(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=".")
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.meta = dict(packages=[], workspace_members=[])
        self.package("yard", ["stages"])

    def package(self, name, tests, units=False, custom=False):
        path = self.folder / (name + ".toml")
        path.write_text('[[test]]\nname = "own"\nharness = false\n' if custom else "")
        targets = [dict(name=t, kind=["test"], test=True, doctest=False,
                        src_path=str(self.folder / "tests" / (t + ".rs"))) for t in tests]
        if units:
            for kind in ["lib", "bin"]:
                targets.append(dict(name=name, kind=[kind], test=True, doctest=kind == "lib",
                                    src_path=str(self.folder / "src" / (kind + ".rs"))))
        self.meta["packages"].append(dict(name=name, id=name, manifest_path=str(path), targets=targets))
        self.meta["workspace_members"].append(name)

    def full(self):
        return checks.plan(self.meta, SHA, "full", [], list(checks.RUNNERS))

    def test_inputs(self):
        for sha in ["main", "a"*39, "a"*41, "0"*39+"z", SHA+"\n", SHA+";ls"]:
            with self.assertRaises(ValueError):
                checks.validate(sha, "full", [], ["linux"])
        for mode, packages, systems in [
            ("full", ["yard"], ["linux"]), ("quick", [], ["macos"]),
            ("quick", ["absent"], ["windows"]), ("quick", ["yard", "yard"], ["linux"]),
            ("quick", ["--workspace"], ["linux"]), ("quick", ["yard;ls"], ["linux"]),
            ("full", [], []), ("full", [], ["linux", "linux"]), ("full", [], ["ubuntu"]),
            ("something", [], ["macos"]),
        ]:
            with self.assertRaises(ValueError):
                checks.plan(self.meta, SHA, mode, packages, systems)

    def test_exactly_once_per_system_and_feature(self):
        big = ["t" + str(i) for i in range(301)]
        self.package("new-package", big + ["own"], units=True, custom=True)
        self.package("empty", [])
        for i in range(9):
            self.package(f"lib{i}", [], units=True)
        data = self.full()
        jobs = data["jobs"]
        self.assertLessEqual(len(jobs), 18)
        self.assertEqual(sum(j["system"] == "macos" for j in jobs.values()), 2)
        self.assertEqual(sum(j["app"] for j in jobs.values()), 1)
        rows = checks.matrix_for(data)
        self.assertEqual({r["runner"] for r in rows if r["id"].startswith("macos")}, set(checks.MAC_IMAGES))
        for system in checks.RUNNERS:
            group = [j for j in jobs.values() if j["system"] == system]
            self.assertCountEqual([p for j in group for p in j["packages"]], self.meta["workspace_members"])
            commands = [c for j in group for c in checks.commands(data, j)]
            for j in group:
                if j["packages"]:
                    self.assertEqual(next(checks.commands(data, j))[0], ["cargo", "fetch", "--locked"])
            self.assertEqual(sum(c[0][1] == "fmt" for c in commands), int(system == "linux"))
            lints = [cmd for cmd, *_ in commands if cmd[1] == "clippy"]
            self.assertEqual(len(lints), 2)
            for cmd in lints:
                self.assertIn("--keep-going", cmd[:cmd.index("--")])
            for feature in checks.FEATURES["full"]:
                actual = Counter()
                for cmd, p, f, targets in commands:
                    if f != feature:
                        continue
                    self.assertEqual(cmd[:6], ["cargo", "test", "--locked", "--no-fail-fast", "-p", p])
                    self.assertEqual("--no-default-features" in cmd, f != "default")
                    self.assertLessEqual(cmd.count("--test"), checks.BATCH[system])
                    actual.update((p, key) for key in targets)
                    if p == "new-package":
                        for key in targets:
                            kind, name = key.split(":")
                            if kind == "test":
                                self.assertIn(name, cmd)
                            else:
                                self.assertIn("--bins" if kind == "bin" else "--" + kind, cmd)
                expected = {(p["name"], t["kind"][0] + ":" + t["name"])
                            for p in self.meta["packages"] for t in p["targets"]}
                expected.update((p["name"], "doc:" + p["name"]) for p in self.meta["packages"]
                                if any(t["doctest"] for t in p["targets"]))
                self.assertEqual(actual, Counter(expected))

    def quick(self):
        return checks.plan(self.meta, SHA, "quick", ["yard"], ["linux"])

    def success(self, data):
        results, statuses = {}, {}
        for key, job in data["jobs"].items():
            runs = []
            for cmd, name, feature, ts in checks.commands(data, job):
                targets = checks.parse_tests("     Running tests\\stages.rs (C:\\t.exe)\n" + EMPTY, ts) if ts else {}
                runs.append(dict(command=cmd, package=name, features=feature, targets=targets, exit_code=0))
            results[key] = dict(job=key, yard_ref=SHA, finished=True, minimum_free_bytes=2**31,
                                runs=runs, errors=[])
            statuses[key] = dict(conclusion="success", started_at="2026-12-01T00:00:00Z",
                                 completed_at="2026-12-01T00:02:00Z")
        return results, statuses

    def test_quick_empty_harness_and_timing(self):
        self.package("unselected", ["x"])
        data = self.quick()
        self.assertEqual(list(data["inventory"]), ["yard"])
        self.assertEqual(data["features"], ["default"])
        report = checks.aggregate(data, *self.success(data), [])
        self.assertTrue(report["passed"])
        system = report["systems"]["linux"]
        self.assertEqual(system["targets"]["run"], 1)
        self.assertEqual(system["tests"]["passed"], 0)
        self.assertEqual(report["jobs"]["linux-test-1"]["seconds"], 120)
        self.assertIn("2.0", checks.summary(report))

    def test_missing_cancelled_disk_and_time(self):
        for reason in ("cancelled", "timed_out", "out of disk", "missing", "partial", "target"):
            data = self.quick()
            results, statuses = self.success(data)
            key = "linux-test-1"
            if reason == "missing":
                del results[key], statuses[key]
            elif reason == "target":
                results[key]["runs"][-1]["targets"] = {}
            elif reason == "partial":
                results[key]["finished"] = False
            elif reason == "out of disk":
                results[key]["errors"].append(reason)
            else:
                statuses[key]["conclusion"] = reason
            report = checks.aggregate(data, results, statuses, [])
            self.assertFalse(report["passed"], reason)
            self.assertEqual(report["systems"]["linux"]["jobs"]["failed"], 1)
            self.assertIn(key, checks.summary(report))

    def test_panics_stages_and_lints(self):
        data = self.quick()
        results, statuses = self.success(data)
        run = results["linux-test-1"]["runs"][-1]
        run.update(exit_code=101, targets=checks.parse_tests(STAGES, data["inventory"]["yard"]))
        for lint in results["linux-lint"]["runs"]:
            lint.update(exit_code=1, diagnostic="error in <crate>")
        report = checks.aggregate(data, results, statuses, [])
        self.assertFalse(report["passed"])
        self.assertEqual(report["stages"][0]["files"], ["crates/yard_ui/src/foo.rs", "crates/yard_ui/src/bar.rs"])
        self.assertEqual(len(report["diagnostics"]), 4)
        failure = report["failures"][0]
        self.assertIn("panicked at", failure["panic"])
        self.assertEqual([failure[k] for k in ("package", "target", "features", "system")],
                         ["yard", "test:stages", "default", "linux"])
        self.assertEqual(report["systems"]["linux"]["tests"], dict(passed=0, ignored=1, failed=1))
        self.assertIn("&lt;crate&gt;", checks.summary(report))
        self.assertIn("needs desktop", checks.summary(report))

    def test_empty_package_is_still_run(self):
        self.package("empty", [])
        data = checks.plan(self.meta, SHA, "quick", ["empty"], ["linux"])
        results, statuses = self.success(data)
        report = checks.aggregate(data, results, statuses, [])
        self.assertTrue(report["passed"])
        self.assertEqual(report["systems"]["linux"]["packages"]["passed"], 1)
        self.assertEqual(report["systems"]["linux"]["targets"]["expected"], 0)

    def test_multiple_failures_have_separate_panic_messages(self):
        output = """     Running tests/two.rs (bin)
test one ... FAILED
test two ... FAILED
---- one stdout ----
panic first
---- two stdout ----
panic second
failures:
test result: FAILED. 0 passed; 2 failed; 0 ignored; 0 measured;
"""
        row = checks.parse_tests(output, {"test:two": "tests/two.rs"})["test:two"]
        self.assertEqual([f["panic"] for f in row["failures"]], ["panic first", "panic second"])
        self.assertTrue(row["complete"])

    def test_interleaved_summary_keeps_counts_and_is_not_a_crash(self):
        for failed in (False, True):
            for noise in ("   0.000s run-start sample 9.9.9 com.example.sample (linux)",
                          "\ntrace one\ntrace two\n"):
                with self.subTest(failed=failed, noise=noise):
                    body = SPLIT_SUMMARY.replace(
                        "   0.000s run-start sample 9.9.9 com.example.sample (linux)", noise)
                    if failed:
                        body = body.replace(" ... ok", " ... FAILED").replace("result: ok", "result: FAILED")
                        body = body.replace("1 passed; 0 failed", "0 passed; 1 failed")
                        body = body.replace("successes:", "failures:")
                        body = body.replace("test result:", "---- product_log_env_wins_over_ci stdout ----\npanic detail\ntest result:")
                    row = checks.parse_tests(HEADING + body, {"test:stages": "stages.rs"},
                                             rc=101 if failed else 0)["test:stages"]
                    self.assertEqual((row["passed"], row["failed"]), (0, 1) if failed else (1, 0))
                    self.assertTrue(row["complete"])
                    self.assertIsNone(checks.crash_evidence(body, 101 if failed else 0))
                    self.assertEqual(len(row["failures"]), int(failed))
                    if failed:
                        self.assertEqual(row["failures"][0], dict(test="product_log_env_wins_over_ci", panic="panic detail"))

    def test_output_between_summary_prefix_and_status(self):
        body = SPLIT_SUMMARY.replace("test result: ok", "test result: trace one\ntrace two\nok")
        row = checks.parse_tests(HEADING + body, {"test:stages": "stages.rs"})["test:stages"]
        self.assertTrue(row["complete"])
        self.assertEqual(row["passed"], 1)
        path = self.folder / "output"
        path.write_text(HEADING + body)
        with patch.object(checks, "process_tree") as tree:
            checks.stop_stalled(None, path, path.stat().st_size, {})
        tree.assert_not_called()

    def test_interleaved_test_results_do_not_lose_failures(self):
        for failed in (False, True):
            for line in ("test product_log_env_wins_over_ci ... trace output\n{status}",
                         "test product_log_env_trace output\nwins_over_ci ... {status}"):
                with self.subTest(failed=failed, line=line):
                    body = SPLIT_SUMMARY.replace("test product_log_env_wins_over_ci ... ok",
                                                 line.format(status="FAILED" if failed else "ok"))
                    if failed:
                        body = body.replace("result: ok", "result: FAILED").replace("1 passed; 0 failed", "0 passed; 1 failed")
                        body = body.replace("successes:\n\nsuccesses:\n    product_log_env_wins_over_ci", "")
                    row = checks.parse_tests(HEADING + body, {"test:stages": "stages.rs"},
                                             rc=101 if failed else 0)["test:stages"]
                    self.assertTrue(row["complete"])
                    self.assertEqual(row["failed"], int(failed))
                    self.assertEqual(len(row["failures"]), int(failed))
                    if failed:
                        self.assertIn("name unavailable", row["failures"][0]["test"])
                        self.assertNotIn("kind", row["failures"][0])

    def test_missing_failure_name_keeps_the_named_failure(self):
        body = STAGES.replace("running 2 tests", "running 3 tests")
        body = body.replace("test other", "test lost trace\nname ... FAILED\ntest other")
        body = body.replace("1 failed;", "2 failed;")
        row = checks.parse_tests(body, {"test:stages": "stages.rs"}, rc=101)["test:stages"]
        self.assertTrue(row["complete"])
        self.assertEqual(row["failed"], 2)
        self.assertEqual(len(row["failures"]), 2)
        self.assertEqual(row["failures"][0]["test"], "what_is_outside_dev_is_in_production")
        self.assertIn("name unavailable", row["failures"][1]["test"])

    def test_summary_does_not_borrow_counts_from_the_next_run_or_target(self):
        for boundary in ("running 1 test\n", "     Running tests/later.rs (later)\nrunning 1 test\n"):
            with self.subTest(boundary=boundary):
                output = (HEADING + "running 1 test\ntest result: ok\n" + boundary
                          + "test later ... ok\ntest result: ok. 1 passed; 0 failed; 0 ignored;\n")
                rows = checks.parse_tests(output, {"test:stages": "stages.rs", "test:later": "later.rs"}, rc=101)
                self.assertEqual(rows["test:stages"]["passed"], 0 if "Running" in boundary else 1)
                self.assertEqual(len(checks.RESULT.findall(output)), 1)
                if "Running" in boundary:
                    self.assertEqual(rows["test:stages"]["failures"][0]["kind"], "crashed")
                    self.assertTrue(rows["test:later"]["complete"])

    def test_crash_after_an_earlier_summary_without_exit_detail(self):
        for body in ("running 1 test\ntest dying ... ",
                     EMPTY + "running 1 test\ntest dying ... "):
            with self.subTest(body=body):
                row = checks.parse_tests(HEADING + body, {"test:stages": "stages.rs"}, rc=101)["test:stages"]
                self.assertFalse(row["complete"])
                self.assertEqual(row["failures"][0]["kind"], "crashed")

    def test_custom_doc_and_incomplete(self):
        output = ("     Running tests/own.rs (bin)\ntest scenario ... ok\n"
                  "     Running tests/unstarted.rs (other)\n   Doc-tests yard\n" + EMPTY)
        rows = checks.parse_tests(output, {"test:own": "tests/own.rs", "test:other": "tests/unstarted.rs",
                                           "doc:yard": None}, ["test:own"])
        self.assertEqual(rows["test:own"]["passed"], 1)
        self.assertFalse(rows["test:other"]["complete"])
        self.assertTrue(rows["doc:yard"]["complete"])
        silent = checks.parse_tests("     Running tests/own.rs (bin)\n", {"test:own": "own.rs"}, ["test:own"])
        self.assertTrue(silent["test:own"]["complete"])

    def test_absent_plan_and_malformed_artifact(self):
        report = checks.collect(self.folder, {}, [], SHA, "full")
        self.assertFalse(report["passed"])
        checks.write(self.folder / "plan.json", self.quick())
        checks.write(self.folder / "linux-lint.json", {"finished": True})
        self.assertFalse(checks.collect(self.folder, {}, [], SHA, "quick")["passed"])

    def test_cleanup_confined_to_test_outputs(self):
        target = self.folder.resolve()
        group = target / "debug/build/yard/abc/out"
        group.mkdir(parents=True)
        other = target / "outside-1234567890123456"
        other.touch()
        checks.remove_binaries(target, "yard", f"     Running tests/a.rs ({other})\n")
        self.assertFalse(group.exists())
        self.assertTrue(other.exists())

    def test_cleanup_retries_folder_until_deleted(self):
        target = self.folder.resolve()
        group = target / "debug/build/yard/abc/out"
        group.mkdir(parents=True)
        real_rmtree = checks.shutil.rmtree
        attempts = 0

        def flaky_rmtree(path, *args, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise PermissionError("busy")
            return real_rmtree(path, *args, **kwargs)

        with patch.object(checks.shutil, "rmtree", side_effect=flaky_rmtree), \
                patch.object(checks.time, "sleep") as sleep:
            checks.remove_binaries(target, "yard", "")
        self.assertEqual(attempts, 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertFalse(group.exists())

    def test_cleanup_leaves_locked_file_removes_siblings_and_logs(self):
        target = self.folder.resolve()
        group = target / "debug/build/yard/abc/out"
        group.mkdir(parents=True)
        locked = group / "locked.exe"
        locked.write_text("locked")
        sibling = group / "sibling.tmp"
        sibling.write_text("sibling")
        deps = target / "debug/deps"
        deps.mkdir(parents=True)
        dep = deps / "yard-1234567890abcdef"
        dep.touch()
        real_unlink = os.unlink
        clock = [0.0]

        def fake_unlink(path, *args, **kwargs):
            if os.fspath(path).endswith("locked.exe"):
                raise PermissionError("busy")
            return real_unlink(path, *args, **kwargs)

        def fake_sleep(seconds):
            clock[0] += seconds

        with patch.dict(os.environ, GITHUB_WORKSPACE=str(target)), \
                patch.object(os, "unlink", side_effect=fake_unlink), \
                patch.object(checks.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(checks.time, "sleep", side_effect=fake_sleep), \
                patch.object(checks.sys, "stdout", new_callable=io.StringIO) as out:
            checks.remove_binaries(target, "yard", f"     Running tests/a.rs ({dep})\n")
        self.assertTrue(locked.exists())
        self.assertFalse(sibling.exists())
        self.assertFalse(dep.exists())
        self.assertLessEqual(clock[0], 10.5)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn("locked.exe", lines[0])
        self.assertNotIn(str(target), lines[0])

    def test_aggregate_accepts_run_without_targets(self):
        data = self.full()
        results, statuses = self.success(data)
        run = next(r for r in results["linux-test-1"]["runs"] if r["package"] == "yard")
        del run["targets"]
        report = checks.aggregate(data, results, statuses, [])
        self.assertFalse(report["passed"])
        self.assertTrue(any("linux-test-1" in error for error in report["errors"]))
        self.assertIn("missing, failed or incomplete targets for yard default",
                      report["jobs"]["linux-test-1"]["errors"])
        self.assertEqual(report["systems"]["linux"]["jobs"]["failed"], 1)
        self.assertEqual(report["jobs"]["linux-lint"]["errors"], [])
        for other in ("windows", "macos"):
            self.assertEqual(report["systems"][other]["jobs"]["failed"], 0)
            self.assertEqual(report["systems"][other]["targets"]["passed"], 2)

    def test_only_unacquired_jobs_requeue_twice_on_alternate_images(self):
        rows = [dict(id="macos-test-1", name="macos-test-1", runner="macos-15")]
        cancelled = dict(status="completed", conclusion="cancelled", runner_id=0, runner_name="",
                         steps=[], started_at="2026-12-31T10:41:53Z")
        for change in (dict(runner_id=1), dict(runner_name="host"), dict(steps=[{}]),
                       dict(status="queued"), dict(conclusion="success")):
            self.assertFalse(checks.retry_matrix(rows, {"macos-test-1": {**cancelled, **change}}, 1))
        self.assertFalse(checks.retry_matrix(rows, {}, 1))
        for number, image in [(1, "macos-26"), (2, "macos-15")]:
            rows = checks.retry_matrix(rows, {rows[0]["name"]: cancelled}, number)
            self.assertEqual(rows[0]["runner"], image)
            self.assertEqual(rows[0]["id"], "macos-test-1")
        self.assertFalse(checks.retry_matrix(rows, {rows[0]["name"]: cancelled}, 3))

    def test_report_recovery_and_capacity_failure_preserve_linux(self):
        data = self.full()
        results, statuses = self.success(data)
        key = "macos-test-1"
        ok = statuses[key]
        cancelled = dict(status="completed", conclusion="cancelled", runner_id=0, steps=[])
        statuses.update({key: cancelled, key + " retry 1": cancelled, key + " retry 2": ok})
        report = checks.aggregate(data, results, statuses, [])
        self.assertTrue(report["passed"])
        self.assertIn("requeued 2", checks.summary(report))
        info = dict(conclusion="cancelled", jobs=[
            dict(name=key, conclusion="cancelled"), dict(name=key + " retry 1", conclusion="cancelled"),
            dict(name="report", conclusion="success")])
        self.assertTrue(checks.workflow_passed(info, report))
        info["jobs"].append(dict(name="linux-test-1", conclusion="failure"))
        self.assertFalse(checks.workflow_passed(info, report))
        statuses[key + " retry 2"] = cancelled
        del results[key]
        report = checks.aggregate(data, results, statuses, [])
        self.assertFalse(report["passed"])
        self.assertEqual(report["capacity_failure"], "macOS not checked")
        self.assertEqual(report["systems"]["linux"]["targets"]["passed"], 2)

    def test_authenticated_job_lookup_retry_and_outage(self):
        env = dict(GH_TOKEN="token", GITHUB_RUN_ID="42", GITHUB_RUN_ATTEMPT="1")
        reply = io.BytesIO(b'{"jobs":[{"name":"a"}]}')
        with patch.dict(os.environ, env), patch.object(checks.time, "sleep"), \
                patch.object(checks.urllib.request, "urlopen", side_effect=[OSError(), reply]) as get:
            self.assertIn("a", checks.github_jobs())
            self.assertEqual(get.call_args.args[0].get_header("Authorization"), "Bearer token")
            get.side_effect = OSError()
            self.assertIsNone(checks.github_jobs())
            self.assertEqual(get.call_count, 6)
        data = self.quick()
        results, _ = self.success(data)
        del results["linux-lint"]
        report = checks.aggregate(data, results, None, [])
        self.assertEqual(report["errors"].count("GitHub job conclusions unavailable"), 1)
        self.assertEqual(report["jobs"]["linux-test-1"]["errors"], [])
        self.assertIn("missing job artifact", report["jobs"]["linux-lint"]["errors"])

    def test_heavy_linux_package_runs_alone(self):
        self.package("yard_app", ["t" + str(i) for i in range(48)])
        for i in range(10):
            self.package(f"tour{i}", [])
        data = self.full()
        self.assertEqual(data["jobs"]["linux-test-1"]["packages"], ["yard_app"])
        self.assertEqual(data["jobs"]["linux-test-1"]["minutes"], 34)
        self.assertGreater(checks.minutes("yard_shell", {}, "full", "windows"),
                           checks.minutes("yard_shell", {}, "full", "linux"))

    def test_diagnostics_group_errors_and_keep_warnings(self):
        self.package("other", ["stages"])
        data = self.full()
        results, statuses = self.success(data)
        text = ("  Updating index\n Downloading abc\n Compiling foo\nwarning: before\n  --> src/lib.rs:2\n"
                "error[E0432]: missing import\n  | ^^^\nerror: another error\n")
        for job in results.values():
            for run in job["runs"]:
                if run["package"]:
                    run.update(exit_code=101, diagnostic=text, targets={})
        report = checks.aggregate(data, results, statuses, [])
        page = checks.summary(report)
        self.assertEqual(list(report["command_errors"]), ["error[E0432]: missing import"])
        self.assertEqual(len(report["command_errors"]["error[E0432]: missing import"]), 6)
        self.assertIn("linux other", page)
        self.assertIn("warning: before", page)
        self.assertIn("error: another error", page)
        self.assertNotIn("Compiling", page)
        self.assertNotIn("Downloading", page)

    def test_clippy_groups_all_crate_errors_and_compares_with_older_runs(self):
        data = self.quick()
        results, statuses = self.success(data)
        lints = [r for r in results["linux-lint"]["runs"] if r["command"][1] == "clippy"]
        for run in lints:
            run.update(exit_code=101, diagnostic="error: shared\nerror: could not compile `one`")
        before = deepcopy(checks.aggregate(data, results, statuses, []))
        for run in before["jobs"]["linux-lint"]["runs"]:
            if run["command"][1] == "clippy":
                run["command"].remove("--keep-going")
        lints[0]["diagnostic"] += "\nerror: second crate\nerror: could not compile `two`"
        after = checks.aggregate(data, results, statuses, [])
        commands = ["linux " + " ".join(r["command"]) for r in lints]
        self.assertEqual(after["command_errors"], {
            "error: shared": sorted(commands), "error: second crate": commands[:1]})
        changes = checks.compare_reports(before, after)
        self.assertEqual([row[-1] for row in changes["New failures"]], ["error: second crate"])
        self.assertFalse(changes["Not rechecked"])

    def test_group_by_test_and_compare_by_feature_and_system(self):
        data = self.full()
        results, statuses = self.success(data)
        before = checks.aggregate(data, *self.success(data), [])
        for job in results.values():
            for run in job["runs"]:
                if run["package"]:
                    run.update(exit_code=101, targets=checks.parse_tests(STAGES, data["inventory"]["yard"]))
        after = checks.aggregate(data, results, statuses, [])
        self.assertEqual(len(checks.grouped_tests(after)), 1)
        self.assertEqual(checks.summary(after).count("### yard / test:stages"), 1)
        self.assertEqual(len(checks.compare_reports(before, after)["New failures"]), 6)
        self.assertEqual(len(checks.compare_reports(after, before)["Gone failures"]), 6)
        self.assertFalse(checks.compare_reports(after, after)["New failures"])
        self.assertFalse(after["passed"])

    def test_against_prints_changes_without_waiving_a_known_failure(self):
        data = self.quick()
        results, statuses = self.success(data)
        lint = results["linux-lint"]["runs"][1]
        lint.update(exit_code=101, diagnostic="error: known\nerror: old")
        before = checks.aggregate(data, results, statuses, [])
        checks.write(self.folder / "before.json", before)
        lint.update(diagnostic="error: known\nerror: new")
        after = checks.aggregate(data, results, statuses, [])

        def download(cmd):
            folder = Path(cmd[cmd.index("--dir")+1])
            checks.write(folder / "report.json", after)
            (folder / "summary.txt").touch()
            return checks.subprocess.CompletedProcess(cmd, 0)

        argv = ["script", "lead", "quick", SHA, "yard", "--out", str(self.folder),
                "--against", str(self.folder / "before.json")]
        with patch.object(checks.sys, "argv", argv), patch.object(checks.subprocess, "check_output",
                side_effect=[json.dumps(dict(workflow_run_id=321)),
                             json.dumps(dict(status="completed", conclusion="failure"))]), \
                patch.object(checks.subprocess, "run", side_effect=download), \
                patch.object(checks.sys, "stdout", new_callable=io.StringIO) as out:
            self.assertTrue(checks.lead())
        self.assertRegex(out.getvalue(), r"New failures 1\n.*error: new")
        self.assertRegex(out.getvalue(), r"Gone failures 1\n.*error: old")
        self.assertNotIn("error: known", out.getvalue())
        self.assertFalse(checks.workflow_passed({"conclusion": "success"}, after))

    def test_watch_publishes_only_unassigned_jobs(self):
        pending = checks.matrix_for(self.quick())
        path = self.folder / "matrix"
        env = dict(PENDING=json.dumps({"include": pending}), RETRY="1", GITHUB_OUTPUT=str(path))
        with patch.dict(os.environ, env), patch.object(checks.time, "sleep"), \
                patch.object(checks, "github_jobs", side_effect=[{}, {
                    "linux-test-1": dict(status="completed", runner_id=0, steps=[], conclusion="cancelled"),
                    "linux-lint": dict(status="in_progress", runner_id=32)}]):
            checks.watch()
        selected = json.loads(path.read_text().split("=", 1)[1])["include"]
        self.assertEqual([row["name"] for row in selected], ["linux-test-1 retry 1"])

    def test_watch_requeues_a_job_cancelled_without_a_runner_after_32_minutes(self):
        row = dict(id="macos-test-1", name="macos-test-1", runner="macos-15")
        clock = [0.0]

        def sleep(seconds):
            clock[0] += seconds

        def jobs():
            status = dict(status="queued", runner_id=0, runner_name="", steps=[])
            if clock[0] >= 32 * 60:
                status.update(status="completed", conclusion="cancelled")
            return {row["name"]: status}

        env = dict(PENDING=json.dumps({"include": [row]}), RETRY="1")
        with patch.dict(os.environ, env), \
                patch.object(checks.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(checks.time, "sleep", side_effect=sleep), \
                patch.object(checks, "github_jobs", side_effect=jobs), \
                patch.object(checks, "output_matrix") as output:
            checks.watch()
        output.assert_called_once_with([
            dict(row, name="macos-test-1 retry 1", runner="macos-26")])
        self.assertEqual(clock[0], 32 * 60)

    def test_no_retry_and_continue_after_failure(self):
        data = checks.plan(self.meta, SHA, "full", [], ["linux"])
        key = "linux-test-1"
        checks.write(self.folder / "plan.json", data)
        env = dict(JOB_ID=key, CARGO_TARGET_DIR=str(self.folder.resolve()))
        success = "     Running tests/stages.rs (bin)\n" + EMPTY
        with patch.object(checks, "DATA", self.folder), patch.dict(os.environ, env), \
                patch.object(checks.subprocess, "check_output", return_value=SHA), \
                patch.object(checks, "free_disk", return_value=2**34), \
                patch.object(checks, "execute", side_effect=[(0, ""), (101, STAGES), (0, success)]) as execute, \
                patch("builtins.print"):
            self.assertTrue(checks.run_job())
        self.assertEqual(execute.call_count, 3)
        result = checks.read(self.folder / (key + ".json"))
        self.assertTrue(result["finished"])
        self.assertEqual([r["features"] for r in result["runs"]], ["", "default", "no-default-features"])
        self.assertEqual([r["exit_code"] for r in result["runs"]], [0, 101, 0])
        self.assertTrue(all(r["seconds"] >= 0 for r in result["runs"]))

    def test_abort_without_output_is_local_to_the_target(self):
        output = HEADING + ABORT + "     Running tests/later.rs (later)\n" + EMPTY
        rows = checks.parse_tests(output, {"test:stages": "tests/stages.rs", "test:later": "tests/later.rs"}, rc=101)
        self.assertTrue(rows["test:later"]["complete"])
        self.assertFalse(rows["test:stages"]["complete"])
        failure, = rows["test:stages"]["failures"]
        self.assertEqual(failure["kind"], "crashed")
        self.assertIn("exit code: 0xc0000409", failure["panic"])
        self.assertIn("no names reported", failure["panic"])
        self.assertIn("no output", failure["panic"])

    def test_abort_keeps_bounded_redacted_tail_and_panic_in_summary(self):
        data = self.quick()
        results, statuses = self.success(data)
        run = results["linux-test-1"]["runs"][-1]
        output = (HEADING + "running 3 tests\ntest done has been running for over 60 seconds\n"
                  "test done ... ok\ntest pending has been running for over 60 seconds\ntest writing ... \n"
                  + "".join(f"line {i}\n" for i in range(60))
                  + "thread 'writing' panicked at src/lib.rs:1:\n"
                  + f"{Path.home()}/file for sampleuser token=private\n" + "x" * 800 + "\n" + ABORT)
        with patch.dict(os.environ, USERNAME="sampleuser"):
            run.update(exit_code=101, targets=checks.parse_tests(output, data["inventory"]["yard"], rc=101))
        report = checks.aggregate(data, results, statuses, [])
        self.assertFalse(report["passed"])
        self.assertEqual(report["systems"]["linux"]["tests"]["passed"], 1)
        page = checks.summary(report)
        self.assertIn("Unfinished tests: pending, writing", page)
        self.assertIn("panicked at src/lib.rs", page)
        self.assertIn("0xc0000409", page)
        self.assertIn("line 3\n", page)
        self.assertIn("~/file", page)
        for private in ("line 2\n", str(Path.home()), "sampleuser", "private", "x" * 513):
            self.assertNotIn(private, page)

    def test_signal_before_or_after_summary_fails_target(self):
        for body in ("running 1 test\ntest dying ... ", EMPTY):
            row = checks.parse_tests(HEADING + body + SIGNAL, {"test:stages": "stages.rs"}, rc=101)["test:stages"]
            self.assertFalse(row["complete"])
            failure, = row["failures"]
            self.assertIn("signal: 6, SIGABRT", failure["panic"])
            if body != EMPTY:
                self.assertIn("Unfinished tests: dying", failure["panic"])

    def test_diagnosis_waits_for_package_and_keeps_first_failure(self):
        data = checks.plan(self.meta, SHA, "full", [], ["linux"])
        key = "linux-test-1"
        checks.write(self.folder / "plan.json", data)
        env = dict(JOB_ID=key, CARGO_TARGET_DIR=str(self.folder.resolve()))
        again = (HEADING + "running 2 tests\ntest earlier ... some output\nok\n"
                 "test writing ... before abort\nthread 'writing' panicked at foo.rs:2:\n" + SIGNAL)
        outputs = [(0, ""), (101, HEADING + ABORT), (101, HEADING + SIGNAL),
                   (0, HEADING + EMPTY), (101, STAGES), (101, again)] + [(0, HEADING + EMPTY)] * 20
        with patch.object(checks, "DATA", self.folder), patch.dict(os.environ, env), \
                patch.object(checks.subprocess, "check_output", return_value=SHA), \
                patch.object(checks, "free_disk", side_effect=lambda job: job.setdefault("minimum_free_bytes", 2**34)), \
                patch.object(checks, "execute", side_effect=outputs) as execute, patch("builtins.print"):
            self.assertTrue(checks.run_job())
        self.assertIn("--no-default-features", execute.call_args_list[2].args[0])
        self.assertEqual(execute.call_count, len(outputs))
        for i, call in enumerate(execute.call_args_list[3:]):
            flags = [] if i < 3 else ["--no-default-features"]
            self.assertEqual(call.args[0], ["cargo", "test", "--locked", "-p", "yard", *flags,
                                            "--test", "stages", "--", "--nocapture", "--test-threads=1"])
            self.assertEqual(call.kwargs["env"]["RUST_BACKTRACE"], "1")
        results, statuses = self.success(data)
        results[key] = checks.read(self.folder / (key + ".json"))
        self.assertEqual(len(results[key]["runs"]), 3)
        report = checks.aggregate(data, results, statuses, [])
        self.assertFalse(report["passed"])
        self.assertEqual(report["systems"]["linux"]["targets"]["failed"], 2)
        page = checks.summary(report)
        self.assertIn("20 passed out of 20, did not reproduce", page)
        for text in ("0xc0000409", "1 passed out of 3", "SIGABRT", "Unfinished tests: writing", "before abort"):
            self.assertIn(text, page)

    def test_diagnosis_limits_runs_and_deadline(self):
        args = ("yard", "no-default-features", "lib:yard", self.folder, 1000)
        with patch.object(checks.time, "monotonic", return_value=5) as now, \
                patch.object(checks, "execute", return_value=(0, HEADING + EMPTY)) as execute:
            self.assertIn("20 passed out of 20", checks.diagnose_crash(*args))
            self.assertEqual(execute.call_count, 20)
            self.assertEqual(execute.call_args.args[0][5:7], ["--no-default-features", "--lib"])
            execute.reset_mock()
            now.side_effect = [5, 5, 185]
            self.assertIn("1 passed out of 1, timed out", checks.diagnose_crash(*args))
            self.assertEqual(execute.call_count, 1)
            self.assertEqual(execute.call_args.args[2], 185)

    def test_stall_stops_only_the_binary_and_reports_unfinished_tests(self):
        data = self.quick()
        key = "linux-test-1"
        results, statuses = self.success(data)
        expected = data["inventory"]["yard"]
        expected["test:later"] = "tests/later.rs"
        (self.folder / "cargo.py").write_text(f"""
import subprocess, sys, time
print('   Compiling yard', flush=True)
time.sleep(.3)
child = subprocess.run([sys.executable, 'bundle.py', '--token', 'private'])
if not child.returncode:
    sys.exit(1)
print('error: test failed')
print('     Running tests/later.rs (later)')
print({EMPTY!r}, flush=True)
time.sleep(.3)
sys.exit(101)
""")
        (self.folder / "bundle.py").write_text("""
import os, subprocess, sys, time
binary = sys.executable
if sys.platform == 'darwin':
    binary = subprocess.check_output(['ps', '-p', str(os.getpid()), '-o', 'comm='], text=True).strip()
print(f'     Running tests/stages.rs ({binary})')
print('running 2 tests')
print('test done has been running for over 60 seconds')
print('test done ... ok')
print('successful stdout is private')
print('test hung has been running for over 60 seconds', flush=True)
time.sleep(15)
""")
        stalls = {}
        result = results[key]
        with patch.object(checks, "ROOT", self.folder), patch.object(checks, "STALL_SECONDS", .1), \
                patch.object(checks, "free_disk", return_value=2**34), \
                patch.object(checks, "sample_stacks", return_value="stack token=private\n" + "x"*50000):
            rc, output = checks.execute([sys.executable, "cargo.py"], result, time.monotonic() + 8, stalls)
        self.assertEqual(rc, 101)
        self.assertFalse(result["errors"])
        rows = checks.parse_tests(output, expected, rc=rc, stalls=stalls)
        self.assertTrue(rows["test:later"]["complete"])
        self.assertFalse(rows["test:stages"]["complete"])
        self.assertEqual(rows["test:stages"]["passed"], 1)
        result["runs"][-1].update(targets=rows, exit_code=rc)
        report = checks.aggregate(data, results, statuses, [])
        self.assertFalse(report["passed"])
        failure, = report["failures"]
        self.assertEqual(failure["kind"], "stalled")
        page = checks.summary(report)
        self.assertIn("yard / test:stages / stalled", page)
        self.assertIn("Unfinished tests: hung", page)
        self.assertIn("bundle.py", page)
        self.assertNotIn("private", page)
        self.assertNotIn("timed out", page)
        if sys.platform == "darwin":
            self.assertIn("stack token=[redacted]", page)
        self.assertLess(len(page), 45000)

    def test_stall_ignores_compilation_completed_harness_and_captured_stdout(self):
        path = self.folder / "output"
        with patch.object(checks, "process_tree") as tree:
            for text in ["   Compiling foo\n", "     Running tests/x.rs (x)\n" + EMPTY, "   Doc-tests yard\n"]:
                path.write_text(text)
                checks.stop_stalled(None, path, path.stat().st_size, {})
            tree.assert_not_called()
        self.assertEqual(checks.stalled_tests("test done\ntest done ... ok\ntest pending ... "), "pending")
        self.assertEqual(checks.stalled_tests("test custom\nsuccesses:\ntest private\n"), "custom")

    def test_resumed_binary_is_not_killed_after_sampling(self):
        path = self.folder / "output"
        path.write_text("     Running tests/x.rs (x)\ntest slow ... ")
        tree = "2 1 cargo test\n3 2 x --show-output\n4 3 x child\n5 1 unrelated\n"
        with patch.object(checks.subprocess, "check_output", return_value=tree), \
                patch.object(checks.sys, "platform", "darwin"), patch.object(checks.os, "kill") as kill, \
                patch.object(checks, "sample_stacks") as sample:
            self.assertEqual(checks.process_tree(2), {3: (2, "x --show-output"), 4: (3, "x child")})
            sample.side_effect = lambda *_: str(path.write_text(path.read_text() + "ok\n"))
            process = Mock(pid=2)
            process.poll.return_value = None
            checks.stop_stalled(process, path, path.stat().st_size, {})
            self.assertEqual(sample.call_args.args[0], 3)
            kill.assert_not_called()

    def test_app_archive_preserves_mode(self):
        data = checks.plan(self.meta, SHA, "quick", ["yard"], ["macos"])
        checks.write(self.folder / "plan.json", data)
        binary = self.folder / "debug/yard"
        binary.parent.mkdir()
        binary.write_text("executable")
        binary.chmod(0o755)
        env = dict(JOB_ID="macos-lint", CARGO_TARGET_DIR=str(self.folder.resolve()))
        saved = Path.cwd()
        try:
            os.chdir(self.folder)
            with patch.object(checks, "DATA", Path.cwd()), patch.dict(os.environ, env), \
                    patch.object(checks.subprocess, "check_output", return_value=SHA), \
                    patch.object(checks, "free_disk", side_effect=lambda job: job.setdefault("minimum_free_bytes", 2**34)), \
                    patch.object(checks, "execute", return_value=(0, "")), patch("builtins.print"):
                self.assertFalse(checks.run_job())
            with checks.tarfile.open(f"yard-{SHA}.tar") as archive:
                self.assertEqual(archive.getnames(), ["yard"])
                self.assertTrue(archive.getmember("yard").mode & 0o111)
        finally:
            os.chdir(saved)

    def test_helper_recovers_cancelled_run_without_report(self):
        def download(cmd):
            if "--pattern" in cmd:
                plan = Path(cmd[cmd.index("--dir")+1]) / "yard-result-plan/plan.json"
                checks.write(plan, self.quick())
            return checks.subprocess.CompletedProcess(cmd, int("--name" in cmd))

        argv = ["script", "lead", "quick", SHA, "yard", "--out", str(self.folder)]
        info = dict(status="completed", conclusion="cancelled", jobs=[
            dict(name="linux-test-1", conclusion="cancelled", startedAt=None, completedAt=None)])
        with patch.object(checks.sys, "argv", argv), patch.object(checks.subprocess, "check_output",
                side_effect=[json.dumps(dict(workflow_run_id=321)), json.dumps(info)]), \
                patch.object(checks.subprocess, "run", side_effect=download), patch("builtins.print"):
            self.assertTrue(checks.lead())
        report = checks.read(self.folder / "report.json")
        self.assertFalse(report["passed"])
        self.assertIn("cancelled", report["jobs"]["linux-test-1"]["errors"])
        self.assertEqual(report["systems"]["linux"]["targets"]["run"], 0)

    def test_skip_notes_and_redaction(self):
        output = "     Running tests/x.rs (bin)\nskipping optional check\n" + EMPTY
        row = checks.parse_tests(output, {"test:x": "tests/x.rs"})["test:x"]
        self.assertEqual(row["skips"], ["skipping optional check"])
        for value in ["token=private", "GITHUB_TOKEN=private", "ghp_private", "Authorization: Bearer private", "https://private@repo"]:
            self.assertNotIn("private", checks.public(value))

    def test_helper_uses_dispatch_id_and_rejects_failed_conclusion(self):
        def download(cmd, **kwargs):
            self.assertEqual(cmd[3], "321")
            checks.write(Path(cmd[cmd.index("--dir")+1]) / "report.json",
                         dict(yard_ref=SHA, mode="quick", passed=True, errors=[], systems={}, jobs={},
                              stages=[], failures=[], skips=[], ignored=[], diagnostics=[]))
            (Path(cmd[cmd.index("--dir")+1]) / "summary.txt").touch()
            return checks.subprocess.CompletedProcess(cmd, 0)

        argv = ["script", "lead", "quick", SHA, "yard", "--out", str(self.folder)]
        with patch.object(checks.sys, "argv", argv), patch.object(checks.subprocess, "check_output",
                side_effect=[json.dumps(dict(workflow_run_id=321)),
                             json.dumps(dict(status="completed", conclusion="failure"))]) as output, \
                patch.object(checks.subprocess, "run", side_effect=download), patch("builtins.print"):
            self.assertTrue(checks.lead())
            self.assertEqual(output.call_args.args[0][3], "321")
            self.assertTrue((self.folder / "report.json").exists())


if __name__ == "__main__":
    unittest.main()
