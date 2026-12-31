"""Icon grid tint/shape pixel checks, settings helpers, and log checks for icon-registry."""

import base64
import json
import math
from pathlib import Path
import re
import struct
import sys
import zlib

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import diagnostic_paths, iter_lifecycle_lines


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


def rgb_dist(a, b):
    return math.sqrt(sum((u - v) ** 2 for u, v in zip(a, b)))


def detect_origin(width, height, channels, rows, is_linux):
    bg = pixel_rgb(rows, channels, width * 3 // 4, height * 3 // 4)
    if not is_linux:
        return 0, 0, bg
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
    return ox, oy, bg


ROW_TINTS = {
    "dark": [
        ("default", "#dce0e5"),
        ("muted", "#a9afbc"),
        ("accent", "#74ade8"),
        ("success", "#a1c181"),
    ],
    "light": [
        ("default", "#242529"),
        ("muted", "#58585a"),
        ("accent", "#5c78e2"),
        ("success", "#669f59"),
    ],
}

COL_ICONS = [
    "icons_tour.beacon",
    "icons_tour.orbit",
    "yard.plus",
    "yard.close",
]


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


def body_left(width, channels, rows, ox, y0, y1, bg, scale):
    """Return the x coordinate past the S47 Activity Bar right border when present."""
    search_lo = ox + int(round(20 * scale))
    search_hi = min(width, ox + int(round(90 * scale)))
    span = max(1, y1 - y0)
    vcols = [
        x for x in range(search_lo, search_hi)
        if sum(1 for y in range(y0, y1) if rgb_dist(pixel_rgb(rows, channels, x, y), bg) > 12) >= int(span * 0.85)
    ]
    if vcols:
        return max(vcols) + max(2, int(round(4 * scale)))
    return ox + int(round(12 * scale))


def find_icon_grid(width, height, channels, rows, ox, oy, bg, scale):
    # Skip past the ~32px custom titlebar so the "yard" window title is never counted as a row.
    y0 = oy + int(round(36 * scale))
    y1 = min(height, oy + int(round(300 * scale)))
    x0 = body_left(width, channels, rows, ox, y0, y1, bg, scale)
    x1 = min(width, x0 + int(round(200 * scale)))
    bands = []
    start = None
    for y in range(y0, y1):
        active = any(rgb_dist(pixel_rgb(rows, channels, x, y), bg) > 18 for x in range(x0, x1))
        if active and start is None:
            start = y
        elif not active and start is not None:
            if y - start >= max(6, int(round(8 * scale))):
                bands.append((start, y))
            start = None
    if start is not None and y1 - start >= max(6, int(round(8 * scale))):
        bands.append((start, y1))

    gap = max(2, int(round(3 * scale)))
    for i in range(len(bands) - 3):
        group = bands[i:i + 4]
        cols_per_row = []
        ok = True
        for top, bot in group:
            xs = [
                x for x in range(x0, x1)
                if any(rgb_dist(pixel_rgb(rows, channels, x, y), bg) > 18 for y in range(top, bot))
            ]
            runs = []
            for x in xs:
                if not runs or x > runs[-1][1] + gap:
                    runs.append([x, x])
                else:
                    runs[-1][1] = x
            if len(runs) != len(COL_ICONS):
                ok = False
                break
            cols_per_row.append(runs)
        if ok:
            return group, cols_per_row
    raise SystemExit(f"Expected 4x4 icon grid below titlebar, could not match in bands: {bands}")


def cell_rect(band, x_run, scale, width, height):
    top, bottom = band
    cy = (top + bottom) // 2
    cx = (x_run[0] + x_run[1]) // 2
    half = max(8, int(round(9 * scale)))
    x0 = max(0, cx - half)
    x1 = min(width, cx + half)
    y0 = max(0, cy - half)
    y1 = min(height, cy + half)
    return x0, y0, x1, y1


def cell_foreground(rows, channels, rect, bg):
    x0, y0, x1, y1 = rect
    mask = set()
    best_dist = -1.0
    best_pt = None
    for y in range(y0, y1):
        for x in range(x0, x1):
            rgb = pixel_rgb(rows, channels, x, y)
            d = rgb_dist(rgb, bg)
            if d > best_dist:
                best_dist = d
                best_pt = (x, y, rgb)
            if d > 22:
                mask.add((x - x0, y - y0))
    return mask, best_pt


def verify_tints(png_path, is_linux, scale, mode, tol=30):
    width, height, channels, rows = read_png(png_path)
    ox, oy, bg = detect_origin(width, height, channels, rows, is_linux)
    bands, cols_per_row = find_icon_grid(width, height, channels, rows, ox, oy, bg, scale)
    tints = ROW_TINTS[mode]
    cells = {}
    evidence = []
    failures = []
    for row_idx, ((tint_name, expected_hex), band, row_cols) in enumerate(zip(tints, bands, cols_per_row)):
        target = parse_hex(expected_hex)
        for icon_name, x_run in zip(COL_ICONS, row_cols):
            rect = cell_rect(band, x_run, scale, width, height)
            mask, best = cell_foreground(rows, channels, rect, bg)
            name = f"row{row_idx}-{tint_name}/{icon_name}"
            cells[name] = (rect, mask, best)
            if len(mask) < 8 or best is None:
                failures.append(f"{name}: too few foreground pixels ({len(mask)})")
                continue
            bx, by, rgb = best
            diff = max(abs(a - e) for a, e in zip(rgb, target))
            actual_hex = f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
            entry = f"{name}@({bx},{by})={actual_hex}(exp {expected_hex},d={diff},fg={len(mask)})"
            evidence.append(entry)
            if diff > tol:
                failures.append(entry)
    print(f"{Path(png_path).name} [{mode}] (origin=({ox},{oy}), bg=#{bg[0]:02x}{bg[1]:02x}{bg[2]:02x}): "
          + "; ".join(evidence))
    if failures:
        raise SystemExit(f"{Path(png_path).name}: icon tint failure: " + "; ".join(failures))
    return (width, height, channels, rows, ox, oy, bg, cells)


def check_theme_tint(args):
    # Usage: theme-tint <dark.png> <light.png> <os> <scale>
    dark_png, light_png, os_name, scale = args[0], args[1], args[2], float(args[3])
    is_linux = os_name == "linux"
    d_info = verify_tints(dark_png, is_linux, scale, "dark")
    l_info = verify_tints(light_png, is_linux, scale, "light")
    d_cells, l_cells = d_info[7], l_info[7]
    for name in d_cells:
        dm = d_cells[name][1]
        lm = l_cells[name][1]
        union = len(dm | lm)
        inter = len(dm & lm)
        iou = inter / union if union else 0.0
        if iou < 0.65:
            raise SystemExit(
                f"Icon {name} shape changed between dark and light themes (IoU={iou:.2f}, dark_fg={len(dm)}, light_fg={len(lm)})."
            )
    print("Verified all 16 icons recolored from One Dark to One Light while preserving shape.")


def rect_diff_count(img_a, img_b, rect, threshold=10):
    _, _, ca, ra = img_a
    _, _, cb, rb = img_b
    x0, y0, x1, y1 = rect
    changed = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            a = pixel_rgb(ra, ca, x, y)
            b = pixel_rgb(rb, cb, x, y)
            if max(abs(u - v) for u, v in zip(a, b)) > threshold:
                changed += 1
    return changed


def check_product_theme(args):
    # Usage: product-theme <before.png> <outline.png> <restored.png> <os> <scale>
    before_png, outline_png, restored_png, os_name, scale = args[0], args[1], args[2], args[3], float(args[4])
    is_linux = os_name == "linux"
    b_info = verify_tints(before_png, is_linux, scale, "dark")
    o_info = verify_tints(outline_png, is_linux, scale, "dark")
    r_info = verify_tints(restored_png, is_linux, scale, "dark")
    img_b = b_info[:4]
    img_o = o_info[:4]
    img_r = r_info[:4]
    b_cells = b_info[7]
    replaced = ("icons_tour.beacon", "yard.plus", "yard.close")
    for name, (rect, mask, _) in b_cells.items():
        diff_outline = rect_diff_count(img_b, img_o, rect)
        diff_restored = rect_diff_count(img_b, img_r, rect)
        icon = name.split("/", 1)[1]
        if icon in replaced:
            if diff_outline < max(6, len(mask) // 8):
                raise SystemExit(
                    f"Expected Tour Outline to change {name}, but only {diff_outline} pixel(s) changed."
                )
        else:
            if diff_outline > 2:
                raise SystemExit(
                    f"Expected Tour Outline to leave {name} unchanged, but {diff_outline} pixel(s) changed."
                )
        if diff_restored > 2:
            raise SystemExit(
                f"Expected restoring Default to return {name} to original pixels, but {diff_restored} pixel(s) differed."
            )
    print("Verified Tour Outline replaced beacon/plus/close while keeping orbit identical and Default restored all 16 icons.")


def check_crop_diff(args):
    # Usage: crop-diff <before.png> <outline.png> <restored.png> <label>
    b_path, o_path, r_path, label = args[0], args[1], args[2], args[3]
    img_b = read_png(b_path)
    img_o = read_png(o_path)
    img_r = read_png(r_path)
    w, h = min(img_b[0], img_o[0], img_r[0]), min(img_b[1], img_o[1], img_r[1])
    rect = (0, 0, w, h)
    d_out = rect_diff_count(img_b, img_o, rect)
    d_res = rect_diff_count(img_b, img_r, rect)
    if d_out < 5:
        raise SystemExit(f"{label}: expected outline icon change, only {d_out} pixel(s) changed.")
    if d_res > 4:
        raise SystemExit(f"{label}: expected Default restore to match before, {d_res} pixel(s) differed.")
    print(f"{label}: outline changed {d_out} pixels; Default restore diff={d_res} pixels.")


def check_logs(args):
    mode, home = args[0], Path(args[1])
    logs = home / "logs"
    rows = []
    for raw in iter_lifecycle_lines(logs):
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    groups = [r for r in rows if r.get("kind") == "group-start"]
    diag = "\n".join(p.read_text(encoding="utf-8-sig", errors="replace") for p in diagnostic_paths(logs))

    if mode == "inactive":
        if any(g.get("name") == "icons-tour-init" for g in groups):
            raise SystemExit("Inactive icons_tour unexpectedly initialized.")
        print("Verified icons-tour-init did not run without ICONS_TOUR.")
        return

    if mode == "unknown-theme":
        matches = re.findall(r'(?m)^\S+\s+WARN\s+\[[^\]]+\]\s+product icon theme "Nothing" is not registered', diag)
        if len(matches) != 1:
            raise SystemExit(f"Expected 1 WARN for unknown product icon theme 'Nothing', found {len(matches)}.")
        print("Verified 1 WARN naming unknown product icon theme 'Nothing'.")
        return

    raise SystemExit(f"Unknown mode {mode!r}")


def main():
    cmd = sys.argv[1]
    if cmd == "write-settings":
        home, payload = Path(sys.argv[2]), load_json_arg(sys.argv[3])
        cfg = home / "config"
        cfg.mkdir(parents=True, exist_ok=True)
        path = cfg / "settings.json"
        tmp = cfg / "settings.json.tmp"
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
        print(f"Wrote settings.json: {json.dumps(payload, separators=(',', ':'))}")
    elif cmd == "theme-tint":
        check_theme_tint(sys.argv[2:])
    elif cmd == "product-theme":
        check_product_theme(sys.argv[2:])
    elif cmd == "crop-diff":
        check_crop_diff(sys.argv[2:])
    elif cmd == "verify-default-dark":
        verify_tints(sys.argv[2], sys.argv[3] == "linux", float(sys.argv[4]), "dark")
    elif cmd == "logs":
        check_logs(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
