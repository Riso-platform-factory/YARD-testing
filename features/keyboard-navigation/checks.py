"""Pixel focus-ring checks and lifecycle trace assertions for keyboard-navigation."""

import json
from pathlib import Path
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


def close_rgb(actual, expected, tolerance):
    return all(abs(a - e) <= tolerance for a, e in zip(actual, expected))


def check_ring(args):
    # Usage: ring <png> <label> <present|absent> [hex=#47679e] [tolerance=22]
    path = Path(args[0])
    label = args[1]
    expect = args[2]
    expected_hex = args[3] if len(args) > 3 else "#47679e"
    tolerance = int(args[4]) if len(args) > 4 else 22
    target = parse_hex(expected_hex)
    width, height, channels, rows = read_png(path)

    # Focus rings sit along the perimeter of the cropped control image.
    matched = []
    min_dist = 999
    closest = None
    for y in range(height):
        for x in range(width):
            rgb = pixel_rgb(rows, channels, x, y)
            dist = max(abs(a - e) for a, e in zip(rgb, target))
            if dist < min_dist:
                min_dist = dist
                closest = (x, y, rgb)
            if dist <= tolerance:
                matched.append((x, y, rgb))

    # Require ring pixels spanning both top/bottom or left/right edges when present.
    if expect == "present":
        if len(matched) < 20:
            raise SystemExit(
                f"{path.name} [{label}]: expected focus ring ({expected_hex} +/-{tolerance}), "
                f"found only {len(matched)} matching pixels (closest {closest}, max channel diff {min_dist})."
            )
        xs = [p[0] for p in matched]
        ys = [p[1] for p in matched]
        if (max(xs) - min(xs)) < max(8, width // 4) and (max(ys) - min(ys)) < max(8, height // 4):
            raise SystemExit(
                f"{path.name} [{label}]: matched {len(matched)} pixels near {expected_hex} "
                f"but span ({min(xs)}..{max(xs)}, {min(ys)}..{max(ys)}) is too narrow for a ring."
            )
        sample = matched[len(matched) // 2]
        print(
            f"{path.name} [{label}]: focus ring present ({len(matched)} px near {expected_hex}, "
            f"sample at ({sample[0]}, {sample[1]}) #{sample[2][0]:02x}{sample[2][1]:02x}{sample[2][2]:02x}, "
            f"span x={min(xs)}..{max(xs)} y={min(ys)}..{max(ys)})."
        )
    elif expect == "absent":
        if len(matched) >= 12:
            sample = matched[0]
            raise SystemExit(
                f"{path.name} [{label}]: expected no focus ring ({expected_hex} +/-{tolerance}), "
                f"found {len(matched)} matching pixels (first at ({sample[0]}, {sample[1]}) "
                f"#{sample[2][0]:02x}{sample[2][1]:02x}{sample[2][2]:02x})."
            )
        print(
            f"{path.name} [{label}]: focus ring absent ({len(matched)} px near {expected_hex}, "
            f"closest max channel diff {min_dist})."
        )
    else:
        raise SystemExit(f"Unknown ring expectation {expect!r}")


def load_trace(home):
    path = Path(home) / "logs/lifecycle.jsonl"
    rows = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def check_trace(args):
    mode, home = args[0], args[1]
    rows = load_trace(home)
    groups = [r for r in rows if r.get("kind") == "group-start"]
    events = [r for r in rows if r.get("kind") == "line"]
    if mode == "inactive":
        if any(g.get("name") == "keyboard-nav-tour-init" for g in groups):
            raise SystemExit("Inactive keyboard_nav_tour unexpectedly initialized.")
        print("Verified keyboard-nav-tour-init did not run without KEYBOARD_NAV_TOUR.")
        return
    if mode == "controls":
        moved = [e for e in events if e.get("message") == "focus moved"]
        if not moved:
            raise SystemExit("Expected TRACE 'focus moved' lines in lifecycle.jsonl.")
        if any(e.get("level") != "TRACE" for e in moved):
            raise SystemExit(f"'focus moved' logged at non-TRACE level: {moved[:3]}")
        directions = {str(e.get("fields", {}).get("direction")) for e in moved}
        if not {"next", "previous"}.issubset(directions):
            raise SystemExit(f"Expected both next and previous focus moves, observed {directions}.")
        print(f"Verified {len(moved)} TRACE 'focus moved' events covering {sorted(directions)}.")
        return
    if mode == "modal":
        moved = [e for e in events if e.get("message") == "modal focus moved"]
        if not moved:
            raise SystemExit("Expected TRACE 'modal focus moved' lines in lifecycle.jsonl.")
        if any(e.get("level") != "TRACE" for e in moved):
            raise SystemExit(f"'modal focus moved' logged at non-TRACE level: {moved[:3]}")
        wrapped = [e for e in moved if e.get("fields", {}).get("wrapped") is True]
        if not wrapped:
            raise SystemExit(f"Expected at least one wrapped modal focus move; saw {moved[-6:]}.")
        print(f"Verified {len(moved)} TRACE 'modal focus moved' events ({len(wrapped)} wrapped).")
        return
    if mode == "composites":
        roving = [e for e in events if e.get("message") == "roving focus"]
        if not roving:
            raise SystemExit("Expected TRACE 'roving focus' lines in lifecycle.jsonl.")
        if any(e.get("level") != "TRACE" for e in roving):
            raise SystemExit(f"'roving focus' logged at non-TRACE level: {roving[:3]}")
        indices = sorted({e.get("fields", {}).get("index") for e in roving})
        if not {0, 1, 2}.issubset(set(indices)):
            raise SystemExit(f"Expected roving focus indices including 0, 1, 2; saw {indices}.")
        print(f"Verified {len(roving)} TRACE 'roving focus' events across indices {indices}.")
        return
    raise SystemExit(f"Unknown trace check mode {mode!r}")


def main():
    cmd = sys.argv[1]
    if cmd == "ring":
        check_ring(sys.argv[2:])
    elif cmd == "trace":
        check_trace(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
