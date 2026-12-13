"""Offline unit tests for spellcheck Linux checks and reporting."""

import json
import os
from pathlib import Path
import shlex
import struct
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from checks import check_logs, check_menu, check_underline
import report as spellcheck_report

MANIFEST = Path(__file__).with_name("feature.json")


def write_rgb_png(path, width, height, pixels):
    """Write a minimal valid 8-bit RGB PNG from a dict {(x, y): (r, g, b)} on neutral background."""
    bg = pixels.get("bg", (255, 255, 255))
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # Filter type None
        for x in range(width):
            r, g, b = pixels.get((x, y), bg)
            raw.extend((r, g, b))

    def chunk(kind, payload):
        crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw)))
        + chunk(b"IEND", b"")
    )
    Path(path).write_bytes(data)


def group(gid, name, fields=None):
    return {"kind": "group-start", "id": gid, "name": name, "fields": fields or {}}


def line(gid, level, message, fields=None, target="yard_ui::spellcheck::backend"):
    return {
        "kind": "line",
        "group": gid,
        "level": level,
        "target": target,
        "message": message,
        "fields": fields or {},
    }


def valid_menu_payload(suggestions=("Check", "Cheek", "Chef")):
    items = [
        {"name": word, "role": "menu item", "enabled": True, "n_actions": 1}
        for word in suggestions
    ]
    items.extend(
        [
            {"name": "Ignore", "role": "menu item", "enabled": True, "n_actions": 1},
            {"name": "Learn in this app", "role": "menu item", "enabled": True, "n_actions": 1},
            {"name": "", "role": "split pane", "enabled": True, "n_actions": 0},
            {"name": "Undo", "role": "menu item", "enabled": True, "n_actions": 0},
            {"name": "Redo", "role": "menu item", "enabled": True, "n_actions": 0},
            {"name": "Cut", "role": "menu item", "enabled": True, "n_actions": 0},
            {"name": "Copy", "role": "menu item", "enabled": True, "n_actions": 0},
            {"name": "Paste", "role": "menu item", "enabled": True, "n_actions": 1},
            {"name": "Select All", "role": "menu item", "enabled": True, "n_actions": 1},
        ]
    )
    return {"menu": {"role": "menu", "name": ""}, "items": items}


class SpellcheckChecksTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.case_dir = self.root / "case"
        self.home = self.case_dir / "home"
        self.logs = self.home / "logs"
        self.logs.mkdir(parents=True)
        (self.logs / "yard.log").write_text("", encoding="utf-8")
        self.env = patch.dict(os.environ, RESULTS=str(self.root))
        self.env.start()
        self.addCleanup(self.env.stop)

    def write_trace(self, records, diag=""):
        (self.logs / "lifecycle.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
            encoding="utf-8",
        )
        (self.logs / "yard.log").write_text(diag, encoding="utf-8")

    def fields_records(self):
        return [
            group(1, "spellcheck-tour-init"),
            group(2, "spellcheck-discover", {"backend": "linux"}),
            line(2, "DEBUG", "spellcheck discovery finished", {"count": 2}),
            group(3, "spellcheck-load", {"backend": "linux"}),
            line(3, "DEBUG", "spellcheck dictionary load finished", {"result": "available", "elapsed_us": 420}),
            group(4, "spellcheck-discover", {"backend": "linux"}),
            line(4, "DEBUG", "spellcheck discovery finished", {"count": 2}),
            group(5, "spellcheck-discover", {"backend": "linux"}),
            line(5, "DEBUG", "spellcheck discovery finished", {"count": 2}),
            group(6, "spellcheck-load", {"backend": "linux"}),
            line(6, "DEBUG", "spellcheck dictionary load finished", {"result": "available", "elapsed_us": 310}),
            group(7, "spellcheck-check", {"backend": "linux"}),
            line(7, "DEBUG", "spellcheck check finished", {"count": 4}),
            group(8, "spellcheck-check", {"backend": "linux"}),
            line(8, "DEBUG", "spellcheck check finished", {"count": 1}),
            group(9, "spellcheck-check", {"backend": "linux"}),
            line(9, "DEBUG", "spellcheck check finished", {"count": 1}),
        ]

    def no_dict_records(self):
        return [
            group(1, "spellcheck-tour-init"),
            group(2, "spellcheck-discover", {"backend": "linux"}),
            line(2, "DEBUG", "spellcheck discovery finished", {"count": 0}),
            line(2, "INFO", "spellcheck unavailable", {"reason": "NoLanguage"}),
            group(3, "spellcheck-discover", {"backend": "linux"}),
            line(3, "DEBUG", "spellcheck discovery finished", {"count": 0}),
            line(3, "INFO", "spellcheck unavailable", {"reason": "NoLanguage"}),
            group(4, "spellcheck-discover", {"backend": "linux"}),
            line(4, "DEBUG", "spellcheck discovery finished", {"count": 0}),
            line(4, "INFO", "spellcheck unavailable", {"reason": "NoLanguage"}),
        ]

    def menu_records(self, suggest_count=3):
        return [
            group(1, "spellcheck-tour-init"),
            group(2, "spellcheck-discover", {"backend": "linux"}),
            line(2, "DEBUG", "spellcheck discovery finished", {"count": 2}),
            group(3, "spellcheck-load", {"backend": "linux"}),
            line(3, "DEBUG", "spellcheck dictionary load finished", {"result": "available", "elapsed_us": 500}),
            group(4, "spellcheck-check", {"backend": "linux"}),
            line(4, "DEBUG", "spellcheck check finished", {"count": 3}),
            group(5, "spellcheck-suggest", {"backend": "linux"}),
            line(5, "DEBUG", "spellcheck suggestions finished", {"count": suggest_count}),
        ]

    def test_fields_linux_requires_exact_loads_checks_no_warns_and_privacy(self):
        self.write_trace(
            self.fields_records(),
            diag="2026-12-13T00:00:00Z WARN [yard_shell::system_events] network unavailable\n",
        )
        check_logs("spellcheck-fields-linux", self.home, MANIFEST)

        for mutation in (
            "one-load",
            "three-loads",
            "wrong-backend",
            "load-failed",
            "two-checks",
            "zero-check-count",
            "trace-warn",
            "diag-warn",
            "private-field",
            "word-leak",
            "unicode-leak",
            "dict-folder-leak",
            "dict-file-leak",
            "stdout-leak",
        ):
            with self.subTest(mutation=mutation):
                rows = self.fields_records()
                diag = ""
                stdout = self.case_dir / "stdout.log"
                if stdout.exists():
                    stdout.unlink()
                if mutation == "one-load":
                    rows = [r for r in rows if r.get("id") != 6 and r.get("group") != 6]
                elif mutation == "three-loads":
                    rows.append(group(10, "spellcheck-load", {"backend": "linux"}))
                    rows.append(
                        line(10, "DEBUG", "spellcheck dictionary load finished", {"result": "available", "elapsed_us": 5})
                    )
                elif mutation == "wrong-backend":
                    rows[1]["fields"]["backend"] = "macos"
                elif mutation == "load-failed":
                    rows[4]["fields"]["result"] = "failed"
                elif mutation == "two-checks":
                    rows = [r for r in rows if r.get("id") != 9 and r.get("group") != 9]
                elif mutation == "zero-check-count":
                    rows[-1]["fields"]["count"] = 0
                elif mutation == "trace-warn":
                    rows.append(line(3, "WARN", "spellcheck dictionary en_US unavailable: failed"))
                elif mutation == "diag-warn":
                    diag = "2026-12-13T00:00:00Z WARN [yard_ui::spellcheck::hunspell] dictionary failed\n"
                elif mutation == "private-field":
                    rows[-1]["fields"]["word"] = "x"
                elif mutation == "word-leak":
                    rows[-1]["message"] += " freind"
                elif mutation == "unicode-leak":
                    diag = "2026-12-13T00:00:00Z INFO [yard_ui] Tôi thich đọc sách\n"
                elif mutation == "dict-folder-leak":
                    diag = "2026-12-13T00:00:00Z INFO [yard_ui] /usr/share/hunspell\n"
                elif mutation == "dict-file-leak":
                    diag = "2026-12-13T00:00:00Z INFO [yard_ui] en_US.aff\n"
                elif mutation == "stdout-leak":
                    stdout.write_text("leaked /usr/share/myspell\n", encoding="utf-8")
                self.write_trace(rows, diag)
                with self.assertRaises(AssertionError):
                    check_logs("spellcheck-fields-linux", self.home, MANIFEST)

    def test_no_dictionaries_linux_requires_nolanguage_info_and_zero_loads(self):
        extra = "/tmp/yard-spellcheck-empty.fixture"
        self.write_trace(self.no_dict_records())
        check_logs(
            "spellcheck-fields-no-dictionaries-linux",
            self.home,
            MANIFEST,
            extra_markers=(extra,),
        )

        for mutation in ("has-load", "has-check", "missing-info", "nonzero-discover", "temp-path-leak", "trace-warn"):
            with self.subTest(mutation=mutation):
                rows = self.no_dict_records()
                diag = ""
                if mutation == "has-load":
                    rows.append(group(10, "spellcheck-load", {"backend": "linux"}))
                elif mutation == "has-check":
                    rows.append(group(10, "spellcheck-check", {"backend": "linux"}))
                elif mutation == "missing-info":
                    rows = [r for r in rows if r.get("level") != "INFO"]
                elif mutation == "nonzero-discover":
                    rows[2]["fields"]["count"] = 1
                elif mutation == "temp-path-leak":
                    diag = f"2026-12-13T00:00:00Z INFO [yard_ui] {extra}\n"
                elif mutation == "trace-warn":
                    rows.append(line(2, "WARN", "spellcheck provider failed"))
                self.write_trace(rows, diag)
                with self.assertRaises(AssertionError):
                    check_logs(
                        "spellcheck-fields-no-dictionaries-linux",
                        self.home,
                        MANIFEST,
                        extra_markers=(extra,),
                    )

    def test_menu_ordering_and_suggestion_privacy(self):
        menu_path = self.case_dir / "menu.json"
        menu_path.write_text(json.dumps(valid_menu_payload()), encoding="utf-8")
        self.assertEqual(check_menu(valid_menu_payload()), ["Check", "Cheek", "Chef"])

        self.write_trace(self.menu_records(suggest_count=3))
        check_logs("spellcheck-menu-smoke", self.home, MANIFEST, menu_json=menu_path)

        # Suggestion count mismatch fails.
        self.write_trace(self.menu_records(suggest_count=2))
        with self.assertRaisesRegex(AssertionError, "does not match"):
            check_logs("spellcheck-menu-smoke", self.home, MANIFEST, menu_json=menu_path)

        # Leaked suggestion word in spellcheck trace or diagnostic log fails
        # (while lowercase "check" in "spellcheck check finished" passed above).
        leaked = self.menu_records(suggest_count=3)
        leaked.append(line(5, "DEBUG", "candidate Cheek"))
        self.write_trace(leaked)
        with self.assertRaisesRegex(AssertionError, "Suggestion leaked in spellcheck lifecycle trace"):
            check_logs("spellcheck-menu-smoke", self.home, MANIFEST, menu_json=menu_path)

        self.write_trace(
            self.menu_records(suggest_count=3),
            diag="2026-12-13T00:00:00Z DEBUG [yard_ui::spellcheck] suggested Chef\n",
        )
        with self.assertRaisesRegex(AssertionError, "Suggestion leaked in spellcheck diagnostic log"):
            check_logs("spellcheck-menu-smoke", self.home, MANIFEST, menu_json=menu_path)

        # Menu structural rejections.
        for bad_name, bad_menu in (
            ("no-suggestions", valid_menu_payload(suggestions=())),
            ("too-many-suggestions", valid_menu_payload(suggestions=("A", "B", "C", "D", "E", "F"))),
            ("placeholder-loading", valid_menu_payload(suggestions=("Loading spelling suggestions\u2026",))),
            ("placeholder-none", valid_menu_payload(suggestions=("No suggestions",))),
            (
                "swapped-ignore-learn",
                {
                    "items": [
                        {"name": "Check", "role": "menu item", "enabled": True, "n_actions": 1},
                        {"name": "Learn in this app", "role": "menu item", "enabled": True, "n_actions": 1},
                        {"name": "Ignore", "role": "menu item", "enabled": True, "n_actions": 1},
                        {"name": "Undo", "role": "menu item", "enabled": True, "n_actions": 0},
                        {"name": "Redo", "role": "menu item", "enabled": True, "n_actions": 0},
                        {"name": "Cut", "role": "menu item", "enabled": True, "n_actions": 0},
                        {"name": "Copy", "role": "menu item", "enabled": True, "n_actions": 0},
                        {"name": "Paste", "role": "menu item", "enabled": True, "n_actions": 1},
                        {"name": "Select All", "role": "menu item", "enabled": True, "n_actions": 1},
                    ]
                },
            ),
            (
                "disabled-suggestion",
                {
                    "items": [
                        {"name": "Check", "role": "menu item", "enabled": True, "n_actions": 0},
                        *valid_menu_payload(suggestions=())["items"],
                    ]
                },
            ),
        ):
            with self.subTest(bad_menu=bad_name):
                with self.assertRaises(AssertionError):
                    check_menu(bad_menu)

    def test_underline_diff_accepts_light_and_dark_and_rejects_missing_or_password(self):
        for theme, bg, warn in (
            ("light", (255, 255, 255), (164, 136, 25)),
            ("dark", (40, 44, 52), (222, 193, 132)),
        ):
            with self.subTest(theme=theme):
                on_png = self.case_dir / f"{theme}-on.png"
                off_png = self.case_dir / f"{theme}-off.png"
                pw_on = self.case_dir / f"{theme}-pw-on.png"
                pw_off = self.case_dir / f"{theme}-pw-off.png"
                underline_pixels = {"bg": bg}
                for x in range(12, 48):
                    underline_pixels[(x, 22 + (x % 2))] = warn
                write_rgb_png(on_png, 80, 30, underline_pixels)
                write_rgb_png(off_png, 80, 30, {"bg": bg})
                write_rgb_png(pw_on, 80, 30, {"bg": bg})
                write_rgb_png(pw_off, 80, 30, {"bg": bg})

                summary = check_underline(
                    on_png, off_png, label="English", password_on=pw_on, password_off=pw_off
                )
                self.assertIn("verified warning underline", summary)

                # Identical images (no underline disappeared) must fail.
                with self.assertRaises(AssertionError):
                    check_underline(off_png, off_png, label="English")

                # Warning pixels in Password must fail.
                with self.assertRaises(AssertionError):
                    check_underline(on_png, off_png, label="English", password_on=on_png, password_off=pw_off)

                # Warning pixels only in the upper band (not an underline) must fail.
                top_pixels = {"bg": bg}
                for x in range(12, 48):
                    top_pixels[(x, 3)] = warn
                top_png = self.case_dir / f"{theme}-top.png"
                write_rgb_png(top_png, 80, 30, top_pixels)
                with self.assertRaises(AssertionError):
                    check_underline(top_png, off_png, label="English")

    def test_report_describes_linux_real_checks_and_windows_smoke(self):
        feature = json.loads(MANIFEST.read_text(encoding="utf-8"))
        stub = SimpleNamespace(
            read_case=lambda name, os_name: {"case": name, "status": "PASS", "detail": "OK.", "evidence": []}
        )
        linux_rows = spellcheck_report.rows(stub, feature, "linux")
        self.assertEqual(
            [r["case"] for r in linux_rows],
            ["spellcheck-fields-linux", "spellcheck-fields-no-dictionaries-linux", "spellcheck-menu-smoke"],
        )
        for row in linux_rows:
            self.assertNotIn("Smoke subset only", row["detail"])
            self.assertIn("Linux", row["detail"])

        win_rows = spellcheck_report.rows(stub, feature, "windows")
        for row in win_rows:
            self.assertIn("Smoke subset only", row["detail"])

    def test_no_dictionaries_linux_exit_trap_cleans_up_under_set_u(self):
        script = Path(__file__).with_name("linux.sh")
        runner_temp = self.root / "runner temp"
        runner_temp.mkdir()

        for fail_step, expected_rc in ((False, 0), (True, 1)):
            with self.subTest(fail_step=fail_step):
                marker_file = self.root / f"cleanup-{fail_step}.txt"
                patterns_file = self.root / f"patterns-{fail_step}.txt"
                created_file = self.root / f"created-{fail_step}.txt"
                cmd = (
                    "set -Eeuo pipefail\n"
                    f"RUNNER_TEMP={shlex.quote(str(runner_temp))}\n"
                    f"feature_root={shlex.quote(str(script.parents[1]))}\n"
                    "slug=spellcheck\n"
                    f"case_dir={shlex.quote(str(self.case_dir))}\n"
                    "case_name=spellcheck-fields-no-dictionaries-linux\n"
                    f"source {shlex.quote(str(script))}\n"
                    "cleanup_case() {\n"
                    "    local status=$?\n"
                    f"    printf '%s\\n' \"$status\" > {shlex.quote(str(marker_file))}\n"
                    "}\n"
                    "start_app() { printf '%s\\n' \"$XDG_DATA_HOME\" > "
                    + shlex.quote(str(created_file))
                    + "; }\n"
                    "trace() { :; }\n"
                    "card() { :; }\n"
                    "sc_atspi() {\n"
                    "    if [[ $1 == wait-status ]]; then\n"
                    f"        printf '%s\\n' \"$3\" >> {shlex.quote(str(patterns_file))}\n"
                    "    fi\n"
                    "}\n"
                    "shot() { :; }\n"
                    "sc_close_clean() { :; }\n"
                    + (
                        "sc_check() { return 1; }\n"
                        if fail_step
                        else "sc_check() { :; }\n"
                    )
                    + "case_body() (\n"
                    "    set -Eeuo pipefail\n"
                    "    trap cleanup_case EXIT\n"
                    "    \"$1\"\n"
                    ")\n"
                    "case_body spellcheck_case\n"
                )
                proc = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True)
                self.assertEqual(proc.returncode, expected_rc, proc.stderr)
                self.assertNotIn("unbound variable", proc.stderr)
                self.assertEqual(marker_file.read_text(encoding="utf-8").strip(), str(expected_rc))
                created_data_home = Path(created_file.read_text(encoding="utf-8").strip())
                self.assertFalse(created_data_home.parent.exists(), "empty_root was not removed by EXIT trap")
                patterns = patterns_file.read_text(encoding="utf-8").splitlines()
                self.assertEqual(
                    patterns,
                    [
                        r"Mixed text · Unavailable \(dictionary missing\)",
                        r"English · Unavailable \(dictionary missing\)",
                        r"Vietnamese · Unavailable \(dictionary missing\)",
                        "Password · Off",
                    ],
                )


if __name__ == "__main__":
    unittest.main()
