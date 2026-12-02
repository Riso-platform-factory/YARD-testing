"""Pixel sampling at named points, theme file management, and log checks for vscode-themes."""

import json
from pathlib import Path
import re
import statistics
import struct
import sys
import zlib


def read_png(path):
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"{path}: not a PNG image")
    pos = 8
    width = height = bit_depth = color_type = None
    idat = bytearray()
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            if bit_depth != 8 or interlace != 0:
                raise SystemExit(f"{path}: unsupported PNG bit_depth={bit_depth} interlace={interlace}")
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise SystemExit(f"{path}: unsupported PNG color_type={color_type}")
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    rows = []
    prev = bytearray(stride)
    idx = 0
    for _ in range(height):
        filt = raw[idx]
        idx += 1
        row = bytearray(raw[idx:idx + stride])
        idx += stride
        if filt == 1:
            for i in range(channels, stride):
                row[i] = (row[i] + row[i - channels]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = row[i - channels] if i >= channels else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = row[i - channels] if i >= channels else 0
                b = prev[i]
                c = prev[i - channels] if i >= channels else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        elif filt != 0:
            raise SystemExit(f"{path}: unsupported PNG filter {filt}")
        rows.append(row)
        prev = row
    return width, height, channels, rows


def pixel_rgb(rows, channels, x, y):
    row = rows[y]
    off = x * channels
    if channels in (3, 4):
        return row[off], row[off + 1], row[off + 2]
    v = row[off]
    return v, v, v


def parse_hex(color):
    text = color.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def detect_origin(width, height, channels, rows, is_linux):
    if not is_linux:
        return 0, 0
    bg = pixel_rgb(rows, channels, width * 3 // 4, height * 3 // 4)
    mid_x = width // 2
    mid_y = height * 3 // 4
    oy = 0
    for y in range(min(40, height)):
        rgb = pixel_rgb(rows, channels, mid_x, y)
        if all(abs(a - b) <= 6 for a, b in zip(rgb, bg)):
            oy = y
            break
    ox = 0
    for x in range(min(40, width)):
        rgb = pixel_rgb(rows, channels, x, mid_y)
        if all(abs(a - b) <= 6 for a, b in zip(rgb, bg)):
            ox = x
            break
    return ox, oy


def median_patch(rows, channels, cx, cy, radius=2):
    rs, gs, bs = [], [], []
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            r, g, b = pixel_rgb(rows, channels, cx + dx, cy + dy)
            rs.append(r)
            gs.append(g)
            bs.append(b)
    return int(statistics.median(rs)), int(statistics.median(gs)), int(statistics.median(bs))


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def check_pixels(args):
    # Usage: pixels <png> <os> <scale> <swatch_hex> <bg_hex> [tolerance=10]
    path = Path(args[0])
    is_linux = args[1] == "linux"
    scale = float(args[2])
    swatch_hex, bg_hex = args[3], args[4]
    tol = int(args[5]) if len(args) > 5 else 10
    width, height, channels, rows = read_png(path)
    ox, oy = detect_origin(width, height, channels, rows, is_linux)
    points = {
        "themes_tour.swatch": (ox + int(round(48 * scale)), oy + int(round(32 * scale)), swatch_hex),
        "window_background": (
            min(width - 24, ox + int(round(300 * scale))),
            min(height - 24, oy + int(round(300 * scale))),
            bg_hex,
        ),
    }
    failures = []
    evidence = []
    for name, (px_x, px_y, expected_hex) in points.items():
        actual = median_patch(rows, channels, px_x, px_y)
        target = parse_hex(expected_hex)
        diff = max(abs(a - e) for a, e in zip(actual, target))
        actual_hex = f"#{actual[0]:02x}{actual[1]:02x}{actual[2]:02x}"
        entry = f"{name}@({px_x},{px_y})={actual_hex} (expected {expected_hex}, diff={diff})"
        evidence.append(entry)
        if diff > tol:
            failures.append(entry)
    print(f"{path.name} (origin=({ox},{oy}), scale={scale}, tol=+/-{tol}): " + "; ".join(evidence))
    if failures:
        raise SystemExit(f"{path.name}: color mismatch at " + "; ".join(failures))


def check_logs(args):
    mode, home = args[0], Path(args[1])
    logs = home / "logs"
    trace_text = (logs / "lifecycle.jsonl").read_text(encoding="utf-8")
    rows = []
    for raw in trace_text.splitlines():
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    groups = [r for r in rows if r.get("kind") == "group-start"]
    diag = "\n".join(p.read_text(encoding="utf-8-sig", errors="replace") for p in logs.glob("yard.log*"))

    if mode == "inactive":
        if any(g.get("name") == "themes-tour-init" for g in groups):
            raise SystemExit("Inactive themes_tour unexpectedly initialized.")
        if any(g.get("name") == "theme-register" and g.get("fields", {}).get("extension") == "themes_tour" for g in groups):
            raise SystemExit("Inactive themes_tour unexpectedly registered themes.")
        print("Verified themes-tour-init did not run without THEMES_TOUR.")
        return

    if mode == "no-missing-dark-modern":
        if re.search(r"(?m)^\S+\s+WARN\s+\[[^\]]+\]\s+theme Dark Modern is not registered", diag):
            raise SystemExit("Unexpected 'theme Dark Modern is not registered' WARN at startup.")
        for forbidden in ("#3ba4cb", "#182d3b", "#c06c4a", "#f4ebe7"):
            if forbidden in diag or forbidden in trace_text:
                raise SystemExit(f"Color value {forbidden!r} leaked into logs.")
        print("Verified no missing-theme warning for Dark Modern and no color values in logs.")
        return

    if mode == "missing-mine":
        matches = re.findall(r"(?m)^\S+\s+WARN\s+\[[^\]]+\]\s+theme Mine is not registered", diag)
        if len(matches) != 1:
            raise SystemExit(f"Expected 1 WARN for unregistered theme Mine after deletion, found {len(matches)}.")
        settings = json.loads((home / "config/settings.json").read_text(encoding="utf-8"))
        if settings.get("theme", {}).get("dark") != "Mine":
            raise SystemExit(f"settings.json lost theme.dark='Mine': {settings}")
        for forbidden in ("#221133", "#113322", "#e11d48"):
            if forbidden in diag or forbidden in trace_text:
                raise SystemExit(f"Color value {forbidden!r} leaked into logs.")
        print("Verified 1 WARN for removed theme 'Mine', settings.json preserved 'Mine', and no color values leaked.")
        return

    raise SystemExit(f"Unknown mode {mode!r}")


def main():
    cmd = sys.argv[1]
    if cmd == "write-settings":
        home, payload = Path(sys.argv[2]), json.loads(sys.argv[3])
        atomic_write(home / "config/settings.json", json.dumps(payload, indent=2) + "\n")
        print(f"Wrote settings.json: {json.dumps(payload, separators=(',', ':'))}")
    elif cmd == "write-theme":
        home, name, payload = Path(sys.argv[2]), sys.argv[3], json.loads(sys.argv[4])
        atomic_write(home / "config/themes" / name, json.dumps(payload, indent=2) + "\n")
        print(f"Wrote config/themes/{name}")
    elif cmd == "remove-theme":
        path = Path(sys.argv[2]) / "config/themes" / sys.argv[3]
        path.unlink()
        print(f"Removed config/themes/{sys.argv[3]}")
    elif cmd == "pixels":
        check_pixels(sys.argv[2:])
    elif cmd == "logs":
        check_logs(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
