"""Settings, PNG pixel/caret diff, OCR panel, and trace checks for a11y-preferences."""

import base64
import json
from pathlib import Path
import re
import statistics
import struct
import subprocess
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


def detect_origin(width, height, channels, rows, is_linux):
    if not is_linux:
        return 0, 0
    # Lower-right interior is the window background; scan past CSD shadow and border.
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


def load_json_arg(arg):
    if arg == "-":
        text = sys.stdin.read()
    elif arg.startswith("base64:"):
        text = base64.b64decode(arg[7:]).decode("utf-8-sig")
    elif arg.startswith("@"):
        text = Path(arg[1:]).read_text(encoding="utf-8-sig")
    else:
        text = arg
    return json.loads(text.lstrip("\ufeff"))


def write_settings(home, payload):
    config = Path(home) / "config"
    config.mkdir(parents=True, exist_ok=True)
    path = config / "settings.json"
    tmp = config / "settings.json.tmp"
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    print(f"Wrote {path.name}: {json.dumps(payload, separators=(',', ':'))}")


def check_settings(home, expected):
    path = Path(home) / "config/settings.json"
    actual = json.loads(path.read_text(encoding="utf-8"))
    if actual != expected:
        raise SystemExit(f"settings.json changed unexpectedly: expected {expected}, got {actual}")
    print(f"Verified settings.json unchanged: {json.dumps(actual, separators=(',', ':'))}")


def check_panel_color(args):
    # Usage: panel-color <png> <os> <scale> <expected_hex> [tolerance=12]
    path = Path(args[0])
    is_linux = args[1] == "linux"
    scale = float(args[2])
    expected_hex = args[3]
    tol = int(args[4]) if len(args) > 4 else 12
    target = parse_hex(expected_hex)
    width, height, channels, rows = read_png(path)
    ox, oy = detect_origin(width, height, channels, rows, is_linux)
    # Locate the bordered panel interior below the ~32px titlebar on the right side (clear of labels,
    # shifted +48px for the S47 Tours Activity Bar).
    px_x = min(width - 24, ox + int(round(408 * scale)))
    bg_above = pixel_rgb(rows, channels, px_x, min(height - 1, oy + int(round(20 * scale))))
    scan_start = oy + int(round(28 * scale))
    scan_end = min(height - 24, oy + int(round(120 * scale)))
    border_y = None
    for y in range(scan_start, scan_end):
        rgb = pixel_rgb(rows, channels, px_x, y)
        if max(abs(a - b) for a, b in zip(rgb, bg_above)) > 8:
            border_y = y
            break
    if border_y is not None:
        px_y = min(height - 16, border_y + int(round(20 * scale)))
    else:
        px_y = min(height - 16, oy + int(round(80 * scale)))
    actual = median_patch(rows, channels, px_x, px_y)
    diff = max(abs(a - e) for a, e in zip(actual, target))
    actual_hex = f"#{actual[0]:02x}{actual[1]:02x}{actual[2]:02x}"
    if diff > tol:
        raise SystemExit(
            f"{path.name}: point panel_top_right ({px_x}, {px_y}) expected {expected_hex} +/-{tol}, "
            f"measured {actual_hex} (origin=({ox}, {oy}), border_y={border_y}, max diff={diff})."
        )
    print(
        f"{path.name}: point panel_top_right ({px_x}, {px_y}) measured {actual_hex} "
        f"(expected {expected_hex}, diff={diff} <= {tol})."
    )


def check_panel_ocr(args):
    # Usage: panel-ocr <tesseract> <png> <pattern> [<pattern>...]
    engine, path = args[0], Path(args[1])
    patterns = args[2:]
    output = subprocess.check_output(
        [engine, str(path), "stdout", "--psm", "6"],
        encoding="utf-8",
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    path.with_suffix(".txt").write_text(output, encoding="utf-8")
    normalized = " ".join(output.split())
    missing = [pat for pat in patterns if not re.search(pat, normalized, re.IGNORECASE)]
    if missing:
        raise SystemExit(f"{path.name} OCR missing {missing}; observed {output.strip()!r}")
    print(f"{path.name} OCR matched {patterns}")


def check_caret_frames(args):
    # Usage: caret <steady|blinking> <png1> <png2> [<png3>...]
    mode = args[0]
    paths = [Path(p) for p in args[1:]]
    images = [read_png(p) for p in paths]
    base_w, base_h, base_c, base_rows = images[0]
    max_changed_pixels = 0
    for idx, (w, h, c, rows) in enumerate(images[1:], 1):
        if (w, h) != (base_w, base_h):
            raise SystemExit(f"Caret frame size mismatch: {paths[0].name} {base_w}x{base_h} vs {paths[idx].name} {w}x{h}")
        changed = 0
        for y in range(h):
            for x in range(w):
                a = pixel_rgb(base_rows, base_c, x, y)
                b = pixel_rgb(rows, c, x, y)
                if max(abs(u - v) for u, v in zip(a, b)) > 8:
                    changed += 1
        if changed > max_changed_pixels:
            max_changed_pixels = changed
    if mode == "steady":
        if max_changed_pixels > 0:
            raise SystemExit(
                f"Expected steady caret across {len(paths)} frames under reduce_motion=on, "
                f"but saw up to {max_changed_pixels} changed pixel(s)."
            )
        print(f"Verified steady caret: {len(paths)} cropped input frames are pixel-identical.")
    elif mode == "blinking":
        if max_changed_pixels < 4:
            raise SystemExit(
                f"Expected blinking caret across {len(paths)} frames under reduce_motion=off, "
                f"but max diff was only {max_changed_pixels} pixel(s)."
            )
        print(f"Verified blinking caret: {len(paths)} cropped input frames differed by up to {max_changed_pixels} pixels.")
    else:
        raise SystemExit(f"Unknown caret mode {mode!r}")


def check_trace(args):
    mode, home = args[0], Path(args[1])
    rows = []
    for raw in iter_lifecycle_lines(home / "logs"):
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    groups = [r for r in rows if r.get("kind") == "group-start"]
    events = [r for r in rows if r.get("kind") == "line"]
    if mode == "inactive":
        if any(g.get("name") == "a11y-prefs-tour-init" for g in groups):
            raise SystemExit("Inactive a11y_prefs_tour unexpectedly initialized.")
        print("Verified a11y-prefs-tour-init did not run without A11Y_PREFS_TOUR.")
        return
    if mode == "linux-text-scale-unsupported":
        found = [
            e for e in events
            if e.get("message") == "unsupported or unavailable preference"
            and e.get("fields", {}).get("preference") == "text_scale"
        ]
        if not found:
            raise SystemExit("Expected debug log marking text_scale unsupported on Linux.")
        print(f"Verified Linux logged text_scale unsupported ({len(found)} event).")
        return
    raise SystemExit(f"Unknown trace mode {mode!r}")


def main():
    cmd = sys.argv[1]
    if cmd == "write-settings":
        write_settings(sys.argv[2], load_json_arg(sys.argv[3]))
    elif cmd == "check-settings":
        check_settings(sys.argv[2], load_json_arg(sys.argv[3]))
    elif cmd == "panel-color":
        check_panel_color(sys.argv[2:])
    elif cmd == "panel-ocr":
        check_panel_ocr(sys.argv[2:])
    elif cmd == "caret":
        check_caret_frames(sys.argv[2:])
    elif cmd == "trace":
        check_trace(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
