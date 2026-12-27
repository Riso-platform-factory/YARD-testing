"""Regression tests for package inspection, runner selection and private evidence."""

import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile


FEATURE = Path(__file__).resolve().parent
REPO = FEATURE.parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checks = load("bundle_symbols_checks", FEATURE / "checks.py")
report = load("bundle_symbols_report", FEATURE / "report.py")
features = load("bundle_symbols_plan", REPO / "scripts/features.py")
GUID = bytes(range(16))
HEADERS = "  [29] .debug_line   PROGBITS   0000000000000000 0001d0 001a3b 00  0 0 1\n"
NOTES = "    Build ID: 12345678abcdef\n"


def pe(name=b"yard.pdb", guid=GUID, age=2):
    data = bytearray(1024)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 128)
    struct.pack_into("<4sHH12xH", data, 128, b"PE\0\0", 0x8664, 1, 240)
    struct.pack_into("<H", data, 152, 0x20b)
    struct.pack_into("<I", data, 152 + 108, 16)
    struct.pack_into("<II", data, 152 + 112 + 6 * 8, 0x1020, 56)
    struct.pack_into("<III", data, 152 + 240 + 12, 0x1000, 512, 512)
    record = b"RSDS" + guid + struct.pack("<I", age) + b"C:\\Users\\private\\" + name + b"\0"
    struct.pack_into("<IIII", data, 544 + 28 + 12, 2, len(record), 0x1100, 768)
    data[768:768 + len(record)] = record
    return bytes(data)


def pdb():
    # A non-contiguous directory, a two-page stream 0, and the info stream on page 7.
    data = bytearray(9 * 512)
    data[:32] = b"Microsoft C/C++ MSF 7.00\r\n\x1aDS\0\0\0"
    struct.pack_into("<6I", data, 32, 512, 1, 9, 524, 0, 3)
    struct.pack_into("<II", data, 3 * 512, 6, 4)
    struct.pack_into("<III", data, 6 * 512, 127, 513, 28)
    struct.pack_into("<III", data, 4 * 512, 5, 8, 7)
    struct.pack_into("<III16s", data, 7 * 512, 20000404, 839, 2, GUID)
    return bytes(data)


class BundleSymbols(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out"
        self.release = self.root / "release"
        self.release.mkdir()

    def test_selection_and_report(self):
        plan = features.selected_features("bundle-symbols")
        self.assertEqual(features.issue_matrix(plan), [])
        feature = plan[0]
        self.assertIsNone(feature["tour"])
        self.assertIn("bundle-symbols", (REPO / "features.txt").read_text().strip().split(","))
        self.assertEqual(feature["cases"], {"linux": ["symbols-tarball", "symbols-deb", "symbols-rpm"],
                                            "windows": ["symbols-inno"]})
        self.assertCountEqual(feature["no_app_cases"], sum(feature["cases"].values(), []))
        for system, names in feature["cases"].items():
            with patch.object(report, "read_case", create=True, side_effect=lambda name, os: name):
                self.assertEqual(report.rows(report, feature, system), names)
        workflow = (REPO / ".github/workflows/runner-tests.yml").read_text()
        standalone = workflow.split('elif [[ ",$YARD_FEATURES," == *,bundle-symbols,* ]]; then')[1].split("fi", 1)[0]
        self.assertIn("libarchive-tools", standalone)
        for step in ("Cache Linux packaging tools", "Provision Linux packaging tools"):
            self.assertIn("',bundle-symbols,'", workflow.split(step + "\n")[1].splitlines()[0])

    def test_linux_checks_extracted_binary_in_every_format(self):
        for fmt, tool, path in [("tarball", "tar", "yard.app/bin/yard"),
                                ("deb", "dpkg-deb", "usr/bin/yard"),
                                ("rpm", "bsdtar", "usr/bin/yard")]:
            with self.subTest(fmt=fmt):
                work = self.root / fmt
                work.mkdir()
                binary = work / "extracted" / path
                evidence = []

                def run(args, **kwargs):
                    if args[0] == tool:
                        binary.parent.mkdir(parents=True)
                        binary.touch(mode=0o755)
                    output = HEADERS if "-SW" in args else NOTES
                    return subprocess.CompletedProcess(args, 0, output, "")

                with patch.object(subprocess, "run", side_effect=run) as invoked, \
                        patch.object(checks.shutil, "which", side_effect=lambda name: name):
                    detail = checks.check_linux(fmt, self.out, self.release, work, evidence)
                self.assertIn("12345678abcdef", detail)
                calls = [c.args[0] for c in invoked.call_args_list]
                self.assertEqual(calls[0][0], tool)
                if fmt == "rpm":
                    self.assertEqual(calls[0], ["bsdtar", "-xf", str(self.out / "yard-0.1.0-1.x86_64.rpm"),
                                                "-C", str(work / "extracted")])
                    self.assertIn("Extracted RPM payload with bsdtar.", evidence)
                self.assertEqual(calls[1:], [["readelf", "-SW", binary], ["readelf", "-n", binary],
                                             ["readelf", "-n", self.release / "yard"]])

    def test_failed_extraction_keeps_sanitized_stderr_only_in_checks(self):
        def fail(args, **kwargs):
            message = f"{args[0]}: unsupported compression in /home/private/build.rpm TOKEN=secret (Input/output error)"
            return subprocess.CompletedProcess(args, 1, None, message)

        results = self.root / "results"
        with patch.object(checks, "bundle", return_value=""), \
                patch.object(checks.shutil, "which", side_effect=lambda name: name if name == "bsdtar" else None), \
                patch.object(subprocess, "run", side_effect=fail):
            checks.main(self.root, results, "linux")
        for fmt, tool in (("rpm", "bsdtar"), ("deb", "dpkg-deb"), ("tarball", "tar")):
            directory = results / f"symbols-{fmt}"
            evidence = (directory / "checks.txt").read_text()
            result = (directory / "result.txt").read_text()
            self.assertIn(f"{tool}: unsupported compression", evidence)
            self.assertNotRegex(evidence, "private|secret")
            self.assertIn("Input/output error", evidence)
            self.assertTrue(result.startswith("FAIL\n"))
            self.assertNotIn("unsupported compression", result)

    def test_rpm_fallback_keeps_failed_tool_diagnostic_and_checks_elf(self):
        def extract(args, **kwargs):
            if args[0] == "bsdtar":
                return subprocess.CompletedProcess(args, 1, "", "compression error")
            if args[0] == "rpm2archive":
                kwargs["stdout"].write(b"payload")
            elif args[0] == "tar":
                binary = Path(args[-1]) / "usr/bin/yard"
                binary.parent.mkdir(parents=True)
                binary.touch(mode=0o755)
            else:
                self.fail(f"unexpected tool {args[0]}")
            return subprocess.CompletedProcess(args, 0, "", "")

        evidence = []
        with patch.object(checks.shutil, "which", side_effect=lambda name: name), \
                patch.object(subprocess, "run", side_effect=extract), \
                patch.object(checks, "run", side_effect=[HEADERS, NOTES, NOTES]):
            detail = checks.check_linux("rpm", self.out, self.release, self.root, evidence)
        self.assertIn("bsdtar exited 1: compression error", evidence)
        self.assertIn("Extracted RPM payload with rpm2archive+tar.", evidence)
        self.assertIn("12345678abcdef", detail)

    def test_rejects_stripped_empty_and_mismatched_elf(self):
        binary = self.root / "binary"
        binary.touch(mode=0o755)
        for outputs in [[HEADERS.replace(".debug_line", ".debug_line_str")],
                        [HEADERS.replace("001a3b", "000000")],
                        [HEADERS, ""], [HEADERS, NOTES, ""], [HEADERS, NOTES, "Build ID: 9999"]]:
            with self.subTest(outputs=outputs), patch.object(checks, "run", side_effect=outputs):
                with self.assertRaises(checks.CheckFailed):
                    checks.verify_elf(binary, self.release / "yard")

    def inno(self, problem=""):
        base = "SymbolProbe-0.1.0-windows-x86_64"
        symbols = self.out / (base + "-symbols")
        symbols.mkdir(parents=True)
        (self.release / "yard.pdb").write_bytes(pdb())
        (symbols / "yard.pdb").write_bytes(b"wrong" if problem == "stale" else pdb())
        if problem == "extra":
            (symbols / "extra.pdb").touch()
        if problem == "renamed":
            (symbols / "yard.pdb").rename(symbols / "SymbolProbe.pdb")
        exe = pe(name=b"other.pdb" if problem == "name" else b"yard.pdb",
                 guid=bytes(16) if problem == "guid" else GUID, age=1 if problem == "age" else 2)
        with zipfile.ZipFile(self.out / (base + ".zip"), "w") as zf:
            zf.writestr("SymbolProbe/SymbolProbe.exe", exe)
            if problem == "zip":
                zf.writestr("another/path/yard.PDB", pdb())
        stdout = f"zip\n{symbols}\n" + ("more\n" if problem == "last" else "")

        def install(args):
            if args[0].name.endswith("-setup.exe"):
                directory = Path(args[-1].removeprefix("/DIR="))
                directory.mkdir()
                (directory / "SymbolProbe.exe").write_bytes(b"other" if problem == "different" else exe)
                if problem == "installer":
                    (directory / "nested").mkdir()
                    (directory / "nested/other.PdB").touch()

        with patch.object(checks, "run", side_effect=install) as invoked:
            try:
                return checks.check_inno(self.out, self.release, self.out.parent, stdout)
            finally:
                if problem in ("", "installer", "different"):
                    self.assertEqual(invoked.call_args.args[0][0].name, "unins000.exe")

    def test_inno_matches_nested_codeview_record_and_noncontiguous_pdb(self):
        detail = self.inno()
        self.assertIn("03020100-0504-0706-0809-0a0b0c0d0e0f", detail)
        self.assertIn("age 2", detail)
        self.assertNotIn("private", detail)

    def test_inno_rejects_mismatch_or_packaged_pdb(self):
        for problem, reason in [("stale", "Cargo"), ("extra", "exactly"), ("renamed", "exactly"),
                                ("name", "name differs"), ("age", "GUID or age"), ("guid", "GUID or age"),
                                ("last", "last"), ("zip", "zip contains"), ("installer", "installation contains"),
                                ("different", "executables differ")]:
            with self.subTest(problem=problem), tempfile.TemporaryDirectory(dir=self.root) as temp:
                self.out = Path(temp) / "out"
                with self.assertRaisesRegex(checks.CheckFailed, reason):
                    self.inno(problem)

    def test_requires_real_headers_and_directory_references(self):
        with self.assertRaises(checks.CheckFailed):
            checks.codeview(pe().replace(b"RSDS", b"XXXX") + b"RSDS" + GUID)
        with self.assertRaises(checks.CheckFailed):
            checks.pdb_identity(b"wrong header" + pdb())

    def test_bundle_uses_fresh_logs_and_rejects_new_errors(self):
        trace = self.root / "lifecycle.jsonl"
        log = self.root / "xtask.log"
        for failure in ("", "trace", "log", "missing"):
            trace.write_text("stale")
            log.write_text("old ERROR [old]\n")

            def build(args, **kwargs):
                self.assertEqual(args[:6], ["cargo", "xtask", "bundle", "linux", "--package", "yard"])
                self.assertEqual(args[6:8], ["--format", "deb"])
                self.assertFalse(trace.exists())
                records = [{"kind": "group-start", "name": "bundle-linux", "fields": {"format": "deb"}}]
                if failure == "trace":
                    records.append({"kind": "line", "level": "ERROR"})
                if failure == "log":
                    with log.open("a") as stream:
                        stream.write("new ERROR [xtask]\n")
                trace.write_text("" if failure == "missing" else "\n".join(map(json.dumps, records)))
                return "ok"

            with self.subTest(failure=failure), patch.object(checks, "run", side_effect=build):
                args = (self.root, self.root, "linux", "deb", self.root / "config", self.out, [])
                if failure:
                    with self.assertRaises(checks.CheckFailed):
                        checks.bundle(*args)
                else:
                    self.assertEqual(checks.bundle(*args), "ok")

    def test_private_paths_and_tool_output_never_reach_results(self):
        results = self.root / "results"
        failed = subprocess.CompletedProcess([], 1, b"secret", b"private")
        with patch.object(subprocess, "run", side_effect=[failed, OSError("secret"), failed]), \
                patch.dict(checks.os.environ, {"CARGO_TARGET_DIR": str(self.root)}):
            checks.main(self.root, results, "linux")
        files = list(results.glob("*/result.txt"))
        self.assertEqual(len(files), 3)
        for file in results.glob("*/*.txt"):
            text = file.read_text()
            self.assertNotRegex(text, "secret|private")
            self.assertNotIn(str(self.root), text)
            if file.name == "result.txt":
                self.assertTrue(text.startswith("FAIL\n"))


if __name__ == "__main__":
    unittest.main()
