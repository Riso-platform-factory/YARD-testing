"""Check the release artifacts from real Linux and Windows bundles (YARD #200)."""

import filecmp
import json
import mmap
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import struct
import sys
import tempfile
import uuid
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from linux_packaging import extract_rpm_archive, run_command


class CheckFailed(Exception):
    """Only fixed text and verified identifiers are safe to publish."""


def extraction_error(message):
    # Keep tool diagnostics in checks.txt without exposing the checkout or runner account.
    message = re.sub(r"(?<![\w.])(?:[A-Za-z]:)?[/\\][^\s\"']+", "<path>", message)
    message = re.sub(r"(?i)\b(\w*(?:token|password|secret|key))\s*[:=]\s*\S+", r"\1=<redacted>", message)
    return " ".join(message.split())[:1000]


def run(args, *, cwd=None, timeout=120, extraction_evidence=None):
    code, stdout, stderr = run_command(
        args, cwd=cwd, timeout=timeout,
        env={**os.environ, "LC_ALL": "C", "XTASK_LIFECYCLE": "info,xtask=debug"},
    )
    if code:
        if extraction_evidence is not None and stderr:
            extraction_evidence.append(extraction_error(stderr))
        raise CheckFailed(f"{Path(args[0]).name} exited {code}")
    return stdout


def bundle(source, target, system, fmt, config, out, evidence):
    trace = target / "lifecycle.jsonl"
    log = target / "xtask.log"
    trace.unlink(missing_ok=True)
    offset = log.stat().st_size if log.is_file() else 0
    args = ["cargo", "xtask", "bundle", system, "--package", "yard"]
    if system == "linux":
        args.extend(["--format", fmt])
    evidence.append(" ".join(args))
    output = run([*args, "--config", config, "--out", out], cwd=source, timeout=3600)
    records = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines() if line]
    if not any(r.get("kind") == "group-start" and r.get("name") == f"bundle-{system}"
               and r.get("fields", {}).get("format") == fmt for r in records):
        raise CheckFailed("Missing xtask bundle lifecycle group")
    with log.open("rb") as stream:
        stream.seek(offset)
        if re.search(rb"(?m)^\S+\s+ERROR\s+\[", stream.read()) or any(r.get("level") == "ERROR" for r in records):
            raise CheckFailed("xtask logged an error")
    evidence.append(f"bundle-{system} format={fmt} exited 0 with no diagnostic or lifecycle errors")
    return output


def verify_elf(binary, cargo_binary):
    if binary.is_symlink() or not binary.is_file() or not os.access(binary, os.X_OK):
        raise CheckFailed("Missing packaged executable")
    headers = run(["readelf", "-SW", binary])
    section = re.search(r"(?m)^\s*\[\s*\d+\]\s+\.debug_line\s+PROGBITS\s+\w+\s+\w+\s+([0-9a-fA-F]+)\b", headers)
    if not section or not int(section[1], 16):
        raise CheckFailed("Missing or empty .debug_line section")

    def build_id(path):
        match = re.search(r"Build ID:\s*([a-fA-F0-9]+)\b", run(["readelf", "-n", path]))
        if not match:
            raise CheckFailed("Missing ELF build ID")
        return match[1]

    identity = build_id(binary)
    if identity != build_id(cargo_binary):
        raise CheckFailed("Packaged ELF build ID differs from Cargo's release binary")
    return f".debug_line ({int(section[1], 16)} bytes), matching Cargo build ID {identity}"


def check_linux(fmt, out, release, work, evidence):
    root = work / "extracted"
    root.mkdir()
    if fmt == "tarball":
        run(["tar", "-xzf", out / "yard-0.1.0-linux-x86_64.tar.gz", "-C", root],
            extraction_evidence=evidence)
        binary = root / "yard.app/bin/yard"
    else:
        binary = root / "usr/bin/yard"
        if fmt == "deb":
            run(["dpkg-deb", "-x", out / "yard_0.1.0_amd64.deb", root], extraction_evidence=evidence)
        else:
            errors = []
            try:
                tool = extract_rpm_archive(out / "yard-0.1.0-1.x86_64.rpm", root, errors=errors)
            except AssertionError:
                raise CheckFailed("RPM extraction failed" if errors else "No RPM extraction tool found") from None
            finally:
                evidence.extend(extraction_error(error) for error in errors)
            evidence.append(f"Extracted RPM payload with {tool}.")
    return f"{binary.relative_to(root)} has " + verify_elf(binary, release / "yard")


def codeview(exe):
    """Locate the RSDS record via the PE32+ debug data directory (directory 6)."""
    pe, = struct.unpack_from("<I", exe, 0x3C)
    optional = pe + 24
    if exe[:2] != b"MZ" or exe[pe:pe + 4] != b"PE\0\0" or exe[optional:optional + 2] != b"\x0b\x02":
        raise CheckFailed("Expected a PE32+ executable")
    count, = struct.unpack_from("<H", exe, pe + 6)
    optional_size, = struct.unpack_from("<H", exe, pe + 20)
    directories, = struct.unpack_from("<I", exe, optional + 108)
    if directories <= 6 or optional_size < 112 + 7 * 8:
        raise CheckFailed("Missing PE debug directory")
    rva, length = struct.unpack_from("<II", exe, optional + 112 + 6 * 8)
    if not rva or not length or length % 28:
        raise CheckFailed("Invalid PE debug directory")
    for index in range(count):
        start = optional + optional_size + index * 40
        address, raw_size, raw = struct.unpack_from("<III", exe, start + 12)
        if not (address <= rva and rva + length <= address + raw_size):
            continue
        directory = raw + rva - address
        for entry in range(directory, directory + length, 28):
            kind, size, _, pointer = struct.unpack_from("<IIII", exe, entry + 12)
            if kind == 2 and 24 < size <= len(exe) - pointer and exe[pointer:pointer + 4] == b"RSDS":
                guid, age = struct.unpack_from("<16sI", exe, pointer + 4)
                path, nul, _ = exe[pointer + 24:pointer + size].partition(b"\0")
                if nul:
                    return PureWindowsPath(path.decode("utf-8")).name, guid, age
    raise CheckFailed("Missing CodeView RSDS record")


def pdb_identity(data):
    """Read the PDB info stream (stream 1) through the MSF 7 block map."""
    if data[:32] != b"Microsoft C/C++ MSF 7.00\r\n\x1aDS\0\0\0":
        raise CheckFailed("Invalid MSF 7 PDB header")
    block, _, _, size, _, index = struct.unpack_from("<6I", data, 32)
    if block not in (512, 1024, 2048, 4096, 8192, 16384, 32768) or size > len(data):
        raise CheckFailed("Invalid PDB directory size")
    blocks = (size + block - 1) // block
    pages = struct.unpack_from(f"<{blocks}I", data, block * index)
    directory = b"".join(data[n * block:(n + 1) * block] for n in pages)[:size]
    count, first, info = struct.unpack_from("<III", directory)
    if count < 2 or info < 28 or info == 0xFFFFFFFF:
        raise CheckFailed("Missing PDB info stream")
    skip = 0 if first == 0xFFFFFFFF else (first + block - 1) // block
    page, = struct.unpack_from("<I", directory, 4 * (1 + count + skip))
    age, guid = struct.unpack_from("<I16s", data, page * block + 8)
    return guid, age


def check_inno(out, release, work, stdout):
    base = "SymbolProbe-0.1.0-windows-x86_64"
    symbols = out / f"{base}-symbols"
    pdb = symbols / "yard.pdb"
    if not symbols.is_dir() or [p.name for p in symbols.iterdir()] != [pdb.name] or not pdb.is_file():
        raise CheckFailed("Expected exactly yard.pdb in the x86_64 symbols folder")
    lines = stdout.splitlines()
    if not lines or Path(lines[-1]) != symbols:
        raise CheckFailed("CLI did not print the symbols folder last")
    if not (release / pdb.name).is_file() or not filecmp.cmp(pdb, release / pdb.name, shallow=False):
        raise CheckFailed("Published yard.pdb differs from Cargo's PDB")
    with zipfile.ZipFile(out / f"{base}.zip") as archive:
        if any(name.lower().endswith(".pdb") for name in archive.namelist()):
            raise CheckFailed("Portable zip contains a PDB")
        exe = archive.read("SymbolProbe/SymbolProbe.exe")
    name, guid, age = codeview(exe)
    if name != pdb.name:
        raise CheckFailed("CodeView PDB name differs from Cargo's PDB name")
    with pdb.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if pdb_identity(data) != (guid, age):
            raise CheckFailed("CodeView GUID or age differs from the published PDB")

    install = work / "installed"
    flags = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    run([out / "SymbolProbe-0.1.0-x86_64-setup.exe", *flags, "/SP-", "/NOICONS", f"/DIR={install}"])
    try:
        if any(p.suffix.lower() == ".pdb" for p in install.rglob("*")):
            raise CheckFailed("Inno installation contains a PDB")
        if (install / "SymbolProbe.exe").read_bytes() != exe:
            raise CheckFailed("Inno and portable executables differ")
    finally:
        run([install / "unins000.exe", *flags])
    return (f"Separate yard.pdb matches Cargo and CodeView (GUID {uuid.UUID(bytes_le=guid)}, age {age}). "
            "Identical Inno and zip executables, neither payload contains a PDB. Symbols path printed last.")


def windows_config(source, work):
    shutil.copyfile(source / "app/yard/icon.png", work / "icon.png")
    config = work / "product.toml"
    config.write_text('name = "SymbolProbe"\nversion = "0.1.0"\nidentifier = "invalid.yard.symbolprobe"\n'
                      'url_scheme = "yardsymbolprobe"\nicon = "icon.png"\n', encoding="utf-8")
    return config


def main(source, results, system):
    target = source / os.environ.get("CARGO_TARGET_DIR", "target")
    feature = json.loads(Path(__file__).with_name("feature.json").read_text(encoding="utf-8"))
    for case in feature["cases"][system]:
        fmt = case.removeprefix("symbols-")
        evidence = []
        try:
            with tempfile.TemporaryDirectory(prefix="yard-symbols-") as tmp:
                work = Path(tmp)
                out = work / "out"
                config = (source / "examples/linux_packaging_fixture/product.toml" if system == "linux"
                          else windows_config(source, work))
                stdout = bundle(source, target, system, fmt, config, out, evidence)
                if system == "linux":
                    detail = check_linux(fmt, out, target / "release", work, evidence)
                else:
                    detail = check_inno(out, target / "release", work, stdout)
            status = "PASS"
        except CheckFailed as error:
            status, detail = "FAIL", str(error)
        except Exception as error:
            # OS and archive exceptions may contain private paths or member names.
            status, detail = "FAIL", f"{case} failed ({type(error).__name__})"
        directory = results / case
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "result.txt").write_text(f"{status}\n{detail}\n", encoding="utf-8")
        (directory / "checks.txt").write_text("\n".join([*evidence, detail]) + "\n", encoding="utf-8")
        print(f"{case}: {status} - {detail}", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]), {"linux": "linux", "win32": "windows"}[sys.platform])
