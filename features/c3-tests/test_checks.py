"""Regressions for the C3 headless cargo test workflow registration and scripts."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PIN = "7284e0bcb86a7eae6d3fa93cebc397afcf269987"
YARD_SHELL_TARGETS = [
    "document_drafts",
    "document_drafts_logging",
    "document_drafts_abort",
    "frame_timing",
    "frame_timing_logging",
    "system_info",
    "system_info_logging",
]

SPEC = importlib.util.spec_from_file_location("c3_tests_checks", ROOT / "features/c3-tests/checks.py")
checks = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checks)


class C3Tests(unittest.TestCase):
    def test_manifest_and_selection(self):
        manifest = json.loads((ROOT / "features/c3-tests/feature.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["commit"], PIN)
        self.assertEqual(manifest["cases"], {"linux": ["c3-tests"], "windows": ["c3-tests"]})
        self.assertEqual(manifest["no_app_cases"], ["c3-tests"])
        workflow = (ROOT / ".github/workflows/runner-tests.yml").read_text(encoding="utf-8")
        default = next(
            line.split("default: ", 1)[1]
            for line in workflow.splitlines()
            if line.strip().startswith("default: ")
        )
        for selection in (default, (ROOT / "features.txt").read_text(encoding="utf-8").strip()):
            self.assertEqual(selection.split(",").count("c3-tests"), 1)

    def test_workflow_registers_linux_and_windows_steps(self):
        workflow = (ROOT / ".github/workflows/runner-tests.yml").read_text(encoding="utf-8")
        linux, rest = workflow.split("\n  windows:", 1)
        windows, _ = rest.split("\n  record:", 1)

        linux_tests = linux.index("- name: Test C3 headless suites without a desktop session")
        linux_tours = linux.index("- name: Run tours")
        self.assertLess(linux_tests, linux_tours)
        linux_block = linux[linux_tests:linux_tours]
        self.assertIn("if: contains(format(',{0},', needs.select.outputs.features), ',c3-tests,')", linux_block)
        self.assertIn("features/c3-tests/linux-tests.sh", linux_block)
        self.assertIn("continue-on-error: true", linux_block)

        win_tests = windows.index("- name: Test C3 headless suites without a desktop session")
        win_tours = windows.index("- name: Run tours")
        self.assertLess(win_tests, win_tours)
        win_block = windows[win_tests:win_tours]
        self.assertIn("if: contains(format(',{0},', needs.select.outputs.features), ',c3-tests,')", win_block)
        self.assertIn("features/c3-tests/windows-tests.ps1", win_block)
        self.assertIn("continue-on-error: true", win_block)

    def test_linux_runs_all_three_cargo_commands_and_propagates_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            cargo = folder / "cargo"
            cargo.write_text('#!/bin/sh\nprintf "CMD:%s\\n" "$*"\nexit "$FAKE_CARGO_STATUS"\n')
            cargo.chmod(0o755)
            for status in (0, 42):
                env = dict(
                    os.environ,
                    PATH=str(folder) + os.pathsep + os.environ["PATH"],
                    RESULTS=str(folder / "results"),
                    FAKE_CARGO_STATUS=str(status),
                )
                result = subprocess.run(
                    ["bash", str(ROOT / "features/c3-tests/linux-tests.sh")],
                    cwd=folder, env=env, text=True, capture_output=True, timeout=10,
                )
                self.assertEqual(result.returncode, status, result.stderr)
                lines = (folder / "results/c3-tests.log").read_text(encoding="utf-8").splitlines()
                self.assertEqual(len(lines), 3)
                for target in YARD_SHELL_TARGETS:
                    self.assertIn(f"--test {target}", lines[0])
                self.assertEqual(lines[1], "CMD:test --locked -p yard_log")
                self.assertEqual(lines[2], "CMD:test --locked -p yard_app --test hang_monitor_logging")
                recorded = (folder / "results/c3-tests/result.txt").read_text(encoding="utf-8").splitlines()
                self.assertEqual(recorded[0], "PASS" if status == 0 else "FAIL")

    def test_windows_script_has_exact_targets(self):
        script = (ROOT / "features/c3-tests/windows-tests.ps1").read_text(encoding="utf-8")
        for target in YARD_SHELL_TARGETS:
            self.assertIn(f"'--test', '{target}'", script)
        self.assertIn("'-p', 'yard_log'", script)
        self.assertIn("'-p', 'yard_app', '--test', 'hang_monitor_logging'", script)
        self.assertIn("Tee-Object -FilePath $log", script)

    def test_checks_evaluate_utf16_and_utf8_logs(self):
        with tempfile.TemporaryDirectory() as temporary:
            log = Path(temporary) / "c3-tests.log"
            sample = "test result: ok. 4 passed; 0 failed;\r\ntest result: ok. 2 passed; 0 failed;\r\n"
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


if __name__ == "__main__":
    unittest.main()
