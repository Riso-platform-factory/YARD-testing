"""Unit tests for system-info clipboard and lifecycle checks."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("system_info_checks", ROOT / "features/system-info/checks.py")
checks = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checks)


class SystemInfoTests(unittest.TestCase):
    def test_clipboard_valid_and_rejections(self):
        good = (
            "yard 0.1.0\n"
            "OS: Linux X11 Ubuntu 24.04.1 LTS\n"
            "Architecture: x86_64\n"
            "GPU: llvmpipe (LLVM 20.1.2, 256 bits) || radv || Mesa 24.0\n"
        )
        checks.check_clipboard(good, home="/tmp/yard-test", hostname="ci-box", username="runner")
        for bad in (
            "",
            good.replace("yard 0.1.0", "other 1.0"),
            good.replace("Linux X11 Ubuntu 24.04.1 LTS", "unknown"),
            good.replace("Linux X11 Ubuntu 24.04.1 LTS", "Windows unknown"),
            "\n".join(line for line in good.splitlines() if not line.startswith("Architecture: ")),
            "\n".join(line for line in good.splitlines() if not line.startswith("GPU: ")),
            good + "Host: ci-box\n",
            good + "User: runner\n",
            good + "Path: /home/runner/yard\n",
            good + r"Path: C:\Users\runner\yard" + "\n",
        ):
            with self.subTest(bad=bad[:60]), self.assertRaises(AssertionError):
                checks.check_clipboard(bad, home="/tmp/yard-test", hostname="ci-box", username="runner")

    def test_trace_accepts_rotated_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            logs = home / "logs"
            logs.mkdir()
            (logs / "lifecycle.old.jsonl").write_text(
                json.dumps({"kind": "group-start", "id": 1, "name": "copy-system-info", "fields": {"gpu": True}}) + "\n",
                encoding="utf-8",
            )
            (logs / "lifecycle.jsonl").write_text(
                json.dumps({"kind": "cut", "t": 1, "file": "lifecycle.old.jsonl"}) + "\n",
                encoding="utf-8",
            )
            checks.check_trace(home)

    def test_trace_rejects_missing_gpu_or_warn(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            logs = home / "logs"
            logs.mkdir()
            (logs / "lifecycle.jsonl").write_text(
                json.dumps({"kind": "group-start", "id": 1, "name": "copy-system-info", "fields": {"gpu": False}}) + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(AssertionError):
                checks.check_trace(home)


if __name__ == "__main__":
    unittest.main()
