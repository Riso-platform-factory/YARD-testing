"""Regressions for the file-watch cargo test workflow registration and scripts."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PIN = "f7fc45eacecebc2f06cd9907e2df1d6f37e3d5d6"
TARGETS = [
    "file_watch",
    "file_watch_native_loss",
    "file_watch_logging",
    "file_watch_pool_and_resilience",
    "file_watch_symlinks",
    "file_watch_symlink_logging",
    "file_watch_start_failure_logging",
]
EXPECTED_ARGS = [
    "test", "--locked", "-p", "yard_shell",
    *[arg for target in TARGETS for arg in ("--test", target)],
]

spec = importlib.util.spec_from_file_location(
    "file_watch_checks", ROOT / "features/file-watch/checks.py"
)
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


class FileWatchTests(unittest.TestCase):
    def test_manifest_and_selection(self):
        manifest = json.loads((ROOT / "features/file-watch/feature.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["commit"], PIN)
        self.assertEqual(manifest["cases"], {"linux": ["file-watch-tests"], "windows": ["file-watch-tests"]})
        self.assertEqual(manifest["no_app_cases"], ["file-watch-tests"])
        workflow = (ROOT / ".github/workflows/runner-tests.yml").read_text(encoding="utf-8")
        default = next(
            line.split("default: ", 1)[1]
            for line in workflow.splitlines()
            if line.strip().startswith("default: ")
        )
        for selection in (default, (ROOT / "features.txt").read_text(encoding="utf-8").strip()):
            self.assertEqual(selection.split(",").count("file-watch"), 1)

    def test_workflow_registers_linux_and_windows_steps(self):
        workflow = (ROOT / ".github/workflows/runner-tests.yml").read_text(encoding="utf-8")
        linux, rest = workflow.split("\n  windows:", 1)
        windows, _ = rest.split("\n  record:", 1)

        linux_build = linux.index("- name: Build pinned YARD for startup checks")
        linux_tests = linux.index("- name: Test file watching without a desktop session")
        linux_tours = linux.index("- name: Run tours")
        self.assertLess(linux_build, linux_tests)
        self.assertLess(linux_tests, linux_tours)
        linux_block = linux[linux_tests:linux_tours]
        self.assertIn("if: contains(format(',{0},', needs.select.outputs.features), ',file-watch,')", linux_block)
        self.assertIn("working-directory: yard", linux_block)
        self.assertIn("features/file-watch/linux-tests.sh", linux_block)
        self.assertIn("continue-on-error: true", linux_block)

        win_build = windows.index("- name: Build pinned YARD for startup checks")
        win_tests = windows.index("- name: Test file watching without a desktop session")
        win_tours = windows.index("- name: Run tours")
        self.assertLess(win_build, win_tests)
        self.assertLess(win_tests, win_tours)
        win_block = windows[win_tests:win_tours]
        self.assertIn("if: contains(format(',{0},', needs.select.outputs.features), ',file-watch,')", win_block)
        self.assertIn("working-directory: yard", win_block)
        self.assertIn("features/file-watch/windows-tests.ps1", win_block)
        self.assertIn("if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }", win_block)
        self.assertIn("continue-on-error: true", win_block)

        self.assertNotIn("windows-tests.ps1", linux)
        self.assertNotIn("linux-tests.sh", windows)

    def test_linux_exact_targets_and_cargo_failure_propagates_through_tee(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            cargo = folder / "cargo"
            cargo.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit "$FAKE_CARGO_STATUS"\n')
            cargo.chmod(0o755)
            for status in (0, 42):
                env = dict(
                    os.environ,
                    PATH=str(folder) + os.pathsep + os.environ["PATH"],
                    RESULTS=str(folder / "results"),
                    FAKE_CARGO_STATUS=str(status),
                )
                result = subprocess.run(
                    ["bash", str(ROOT / "features/file-watch/linux-tests.sh")],
                    cwd=folder, env=env, text=True, capture_output=True, timeout=10,
                )
                self.assertEqual(result.returncode, status, result.stderr)
                args = (folder / "results/file-watch-tests.log").read_text(encoding="utf-8").splitlines()
                self.assertEqual(args, EXPECTED_ARGS)
                expected_status = "PASS" if status == 0 else "FAIL"
                recorded = (folder / "results/file-watch-tests/result.txt").read_text(encoding="utf-8").splitlines()
                self.assertEqual(recorded[0], expected_status)
                self.assertIn("file-watch-tests.log", recorded[1])
                self.assertTrue((folder / "results/file-watch-tests/checks.txt").is_file())

    def test_windows_script_exact_targets_and_tee(self):
        script = (ROOT / "features/file-watch/windows-tests.ps1").read_text(encoding="utf-8")
        self.assertIn("& cargo test --locked -p yard_shell", script)
        for target in TARGETS:
            self.assertIn(f"--test {target}", script)
        self.assertIn("Tee-Object -FilePath $log", script)
        self.assertIn("file-watch-tests.log", script)
        self.assertIn("result.txt", script)
        self.assertIn("checks.txt", script)
        self.assertIn("$status = 'PASS'", script)
        self.assertIn("$status = 'FAIL'", script)
        self.assertIn("if ($code -ne 0) { exit $code }", script)

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell is unavailable on this host")
    def test_windows_fake_cargo_propagates_failure_through_tee(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            cargo = folder / "cargo"
            cargo.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit "$FAKE_CARGO_STATUS"\n')
            cargo.chmod(0o755)
            for status in (0, 42):
                env = dict(
                    os.environ,
                    PATH=str(folder) + os.pathsep + os.environ["PATH"],
                    RESULTS=str(folder / "results"),
                    FAKE_CARGO_STATUS=str(status),
                )
                result = subprocess.run(
                    ["pwsh", "-NoProfile", "-File", str(ROOT / "features/file-watch/windows-tests.ps1")],
                    cwd=folder, env=env, text=True, capture_output=True, timeout=10,
                )
                self.assertEqual(result.returncode, status, result.stderr)
                args = (folder / "results/file-watch-tests.log").read_text(encoding="utf-8").splitlines()
                self.assertEqual(args, EXPECTED_ARGS)
                expected_status = "PASS" if status == 0 else "FAIL"
                recorded = (folder / "results/file-watch-tests/result.txt").read_text(encoding="utf-8-sig").splitlines()
                self.assertEqual(recorded[0], expected_status)
                self.assertIn("file-watch-tests.log", recorded[1])

    def test_checks_evaluate_log(self):
        with tempfile.TemporaryDirectory() as temporary:
            results = Path(temporary)
            log = results / "file-watch-tests.log"
            self.assertEqual(checks.evaluate(log)[0], "FAIL")
            log.write_text("test result: ok. 4 passed; 0 failed; 0 ignored;\ntest result: ok. 0 passed; 0 failed;\n")
            self.assertEqual(checks.evaluate(log)[0], "PASS")
            log.write_text("test result: ok. 4 passed; 0 failed;\ntest result: FAILED. 3 passed; 1 failed;\n")
            self.assertEqual(checks.evaluate(log)[0], "FAIL")
            log.write_text("compiling yard_shell\n")
            self.assertEqual(checks.evaluate(log)[0], "FAIL")
            sample = "test result: ok. 4 passed; 0 failed;\r\ntest result: ok. 0 passed; 0 failed;\r\n"
            for name, payload in (
                ("utf-16-bom", sample.encode("utf-16")),
                ("utf-16-le-nobom", sample.encode("utf-16-le")),
                ("utf-8-bom", sample.encode("utf-8-sig")),
                ("utf-8", sample.encode("utf-8")),
            ):
                with self.subTest(encoding=name):
                    log.write_bytes(payload)
                    status, detail = checks.evaluate(log)
                    self.assertEqual(status, "PASS", detail)
                    self.assertIn("2 summaries", detail)
            log.write_bytes("test result: FAILED. 1 passed; 1 failed;\r\n".encode("utf-16"))
            self.assertEqual(checks.evaluate(log)[0], "FAIL")

    def test_checks_main_does_not_abort_and_preserves_recorded_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            results = Path(temporary)
            script = ROOT / "features/file-watch/checks.py"
            # Missing log records FAIL without exiting non-zero (so tours keep running).
            proc = subprocess.run(["python3", str(script), str(results), str(results)],
                                  text=True, capture_output=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual((results / "file-watch-tests/result.txt").read_text().splitlines()[0], "FAIL")

            # Already recorded FAIL is preserved even if the log has ok summaries.
            (results / "file-watch-tests.log").write_text("test result: ok. 4 passed; 0 failed;\n")
            checks.write_result(results, "FAIL", "File-watch cargo tests failed (exit 42). See file-watch-tests.log.")
            proc = subprocess.run(["python3", str(script), str(results), str(results)],
                                  text=True, capture_output=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            recorded = (results / "file-watch-tests/result.txt").read_text().splitlines()
            self.assertEqual(recorded[0], "FAIL")
            self.assertIn("exit 42", recorded[1])

            # Passing log without a prior FAIL records PASS.
            (results / "file-watch-tests/result.txt").unlink()
            proc = subprocess.run(["python3", str(script), str(results), str(results)],
                                  text=True, capture_output=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual((results / "file-watch-tests/result.txt").read_text().splitlines()[0], "PASS")

    def test_failed_file_watch_renders_and_verify_refuses(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            results = folder / "results"
            cargo = folder / "cargo"
            cargo.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit "$FAKE_CARGO_STATUS"\n')
            cargo.chmod(0o755)
            summary = folder / "summary.md"
            base_env = dict(
                os.environ,
                PATH=str(folder) + os.pathsep + os.environ["PATH"],
                RESULTS=str(results),
                YARD_FEATURES="file-watch",
                GITHUB_SERVER_URL="https://example.invalid",
                GITHUB_REPOSITORY="org/repo",
                GITHUB_RUN_ID="123",
                GITHUB_STEP_SUMMARY=str(summary),
            )
            for status, expect_verify in ((42, 1), (0, 0)):
                env = dict(base_env, FAKE_CARGO_STATUS=str(status))
                run = subprocess.run(
                    ["bash", str(ROOT / "features/file-watch/linux-tests.sh")],
                    cwd=folder, env=env, text=True, capture_output=True, timeout=10,
                )
                self.assertEqual(run.returncode, status, run.stderr)
                render = subprocess.run(
                    ["python3", str(ROOT / "scripts/results.py"), "render", "linux"],
                    cwd=ROOT, env=env, text=True, capture_output=True, timeout=10,
                )
                self.assertEqual(render.returncode, 0, render.stderr)
                data = json.loads((results / "results.json").read_text(encoding="utf-8"))
                row, = data["results"]
                self.assertEqual(row["case"], "file-watch-tests")
                self.assertEqual(row["status"], "FAIL" if status else "PASS")
                self.assertIn("file-watch-tests.log", row["detail"])
                self.assertIn("file-watch-tests.log", row["evidence"])
                verify = subprocess.run(
                    ["python3", str(ROOT / "scripts/results.py"), "verify"],
                    cwd=ROOT, env=env, text=True, capture_output=True, timeout=10,
                )
                self.assertEqual(verify.returncode, expect_verify, verify.stderr)


if __name__ == "__main__":
    unittest.main()
