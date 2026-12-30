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
PIN = "0048f6c5543132d81c3e2bb677bc92bd30929203"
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
        self.assertNotIn("continue-on-error", linux_block)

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
        self.assertNotIn("continue-on-error", win_block)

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

    def test_windows_script_exact_targets_and_tee(self):
        script = (ROOT / "features/file-watch/windows-tests.ps1").read_text(encoding="utf-8")
        self.assertIn("& cargo test --locked -p yard_shell", script)
        for target in TARGETS:
            self.assertIn(f"--test {target}", script)
        self.assertIn("Tee-Object -FilePath $log", script)
        self.assertIn("file-watch-tests.log", script)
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


if __name__ == "__main__":
    unittest.main()
