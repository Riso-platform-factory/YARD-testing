"""Pixel focus-ring checks and lifecycle trace assertions for keyboard-navigation."""

import json
from pathlib import Path
import struct
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import iter_lifecycle_lines
import zlib


def read_png(path):
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"{path}: not a PNG image")
    pos = 8
    width = height = bit_depth = color_type = None
    plte = None
    idat = bytearray()
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            if interlace != 0:
                raise SystemExit(f"{path}: unsupported PNG interlace={interlace}")
            if color_type == 3:
                if bit_depth not in (1, 2, 4, 8):
                    raise SystemExit(f"{path}: unsupported indexed PNG bit_depth={bit_depth}")
            elif bit_depth != 8:
                raise SystemExit(f"{path}: unsupported PNG bit_depth={bit_depth}")
        elif kind == b"PLTE":
            plte = [chunk[i:i + 3] for i in range(0, len(chunk), 3)]
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break
    samples_per_pixel = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if samples_per_pixel is None:
        raise SystemExit(f"{path}: unsupported PNG color_type={color_type}")
    if color_type == 3 and not plte:
        raise SystemExit(f"{path}: indexed PNG missing PLTE chunk")
    raw = zlib.decompress(bytes(idat))
    stride = (width * samples_per_pixel * bit_depth + 7) // 8
    bpp = max(1, (samples_per_pixel * bit_depth + 7) // 8)
    rows = []
    prev = bytearray(stride)
    idx = 0
    for _ in range(height):
        filt = raw[idx]
        idx += 1
        row = bytearray(raw[idx:idx + stride])
        idx += stride
        if filt == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        elif filt != 0:
            raise SystemExit(f"{path}: unsupported PNG filter {filt}")
        prev = row
        if color_type == 3:
            rgb = bytearray(width * 3)
            mask = (1 << bit_depth) - 1
            ppb = 8 // bit_depth
            for x in range(width):
                ci = (row[x // ppb] >> (8 - bit_depth * (1 + (x % ppb)))) & mask
                rgb[x * 3:x * 3 + 3] = plte[ci]
            rows.append(rgb)
        else:
            rows.append(row)
    out_channels = 3 if color_type == 3 else samples_per_pixel
    return width, height, out_channels, rows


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
    # Usage: ring <png> <label> <present|absent> [hex] [tolerance=22]
    path = Path(args[0])
    label = args[1]
    expect = args[2]
    width, height, channels, rows = read_png(path)
    if len(args) > 3:
        expected_hex = args[3]
    else:
        # Infer One Light (#7d82e8) vs One Dark (#47679e) border.focused from background luminance.
        corners = [
            pixel_rgb(rows, channels, 0, 0),
            pixel_rgb(rows, channels, width - 1, 0),
            pixel_rgb(rows, channels, 0, height - 1),
            pixel_rgb(rows, channels, width - 1, height - 1),
        ]
        avg_luma = sum(r + g + b for r, g, b in corners) / (3 * len(corners))
        expected_hex = "#7d82e8" if avg_luma > 128 else "#47679e"
    tolerance = int(args[4]) if len(args) > 4 else 22
    target = parse_hex(expected_hex)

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
    rows = []
    for raw in iter_lifecycle_lines(Path(home) / "logs"):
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
