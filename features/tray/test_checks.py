"""Unit tests for tray accessibility tree verification (AT-SPI and UIA)."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks


def _card_nodes(button_role="push button", status_role="status bar", status="Waiting for a tray",
                order=checks.BUTTONS, positions=None, status_in_text=False):
    default_positions = [
        {"x": 80, "y": 140, "w": 84, "h": 28},
        {"x": 176, "y": 140, "w": 98, "h": 28},
        {"x": 286, "y": 140, "w": 94, "h": 28},
        {"x": 80, "y": 260, "w": 86, "h": 28},
    ]
    positions = positions or default_positions
    nodes = [
        {"role": button_role, "name": label, "text": "", "bounds": rect}
        for label, rect in zip(order, positions)
    ]
    if status is not None:
        nodes.append({
            "role": status_role,
            "name": "" if status_in_text else status,
            "text": status if status_in_text else "",
            "bounds": {"x": 80, "y": 180, "w": 240, "h": 18},
        })
    return nodes


class TrayTreeChecksTests(unittest.TestCase):
    def test_card_and_status_pass_on_linux_and_windows_roles(self):
        for btn_role, st_role in (("push button", "status bar"), ("ControlType.Button", "ControlType.StatusBar")):
            with self.subTest(button_role=btn_role):
                nodes = _card_nodes(btn_role, st_role, "Say hello: 0 · Inner: 0 · Activations: 0")
                checks.check_tree(nodes, "card")
                checks.check_tree(nodes, "status", "Say hello: 0 · Inner: 0 · Activations: 0")
                self.assertEqual(checks.check_tree(nodes, "button", "Show tray"), (122, 154))
                self.assertEqual(checks.check_tree(nodes, "button", "Change menu"), (225, 154))

    def test_status_reads_text_field_fallback_and_rejects_mismatch(self):
        nodes = _card_nodes(status="InvalidIcon · tray icon is not a valid PNG", status_in_text=True)
        checks.check_tree(nodes, "status", "InvalidIcon · tray icon is not a valid PNG")
        with self.assertRaises(SystemExit):
            checks.check_tree(nodes, "status", "Tray shown")

    def test_card_rejects_swapped_missing_duplicate_or_hidden_buttons(self):
        swapped = _card_nodes(order=("Change menu", "Show tray", "Remove tray", "Invalid icon"))
        with self.assertRaises(SystemExit):
            checks.check_tree(swapped, "card")

        missing = _card_nodes()[:-2]
        with self.assertRaises(SystemExit):
            checks.check_tree(missing, "card")

        dup = _card_nodes()
        dup.append(dict(dup[0]))
        with self.assertRaises(SystemExit):
            checks.check_tree(dup, "card")

        hidden = _card_nodes()
        hidden[0]["offscreen"] = True
        with self.assertRaises(SystemExit):
            checks.check_tree(hidden, "card")

        zero = _card_nodes()
        zero[1]["bounds"] = {"x": 176, "y": 140, "w": 0, "h": 28}
        with self.assertRaises(SystemExit):
            checks.check_tree(zero, "card")

    def test_cli_tree_subcommand_accepts_utf8_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nodes.json"
            nodes = _card_nodes("ControlType.Button", "ControlType.StatusBar", "Waiting for a tray")
            path.write_bytes(json.dumps(nodes).encode("utf-8-sig"))
            out = subprocess.check_output(
                [sys.executable, str(Path(__file__).with_name("checks.py")), "tree", str(path), "button", "Remove tray"],
                encoding="utf-8",
            ).strip()
            self.assertEqual(out, "333 154")


if __name__ == "__main__":
    unittest.main()
