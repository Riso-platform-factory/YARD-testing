"""Trace, log privacy, .theme INI, and 1x PNG swatch/region checks for windows-forced-colors."""

import argparse
import base64
import json
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys
import time
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

ROLES = (
    "Window",
    "WindowText",
    "ButtonFace",
    "ButtonText",
    "Highlight",
    "HighlightText",
    "GrayText",
    "Hotlight",
)

THEME_INI_KEYS = {
    "Window": "Window",
    "WindowText": "WindowText",
    "ButtonFace": "ButtonFace",
    "ButtonText": "ButtonText",
    "Highlight": "Hilight",
    "HighlightText": "HilightText",
    "GrayText": "GrayText",
    "Hotlight": "HotTrackingColor",
}

# Fixed palettes from examples/windows_forced_colors_tour/src/palettes.rs, in role order.
FIXED_PALETTES = {
    "aquatic": [0x202020, 0xFFFFFF, 0x202020, 0xFFFFFF, 0x8EE3F0, 0x263B50, 0xA6A6A6, 0x75E9FC],
    "desert": [0xFFFAEF, 0x3D3D3D, 0xFFFAEF, 0x202020, 0x903909, 0xFFF5E3, 0x676767, 0x1C5E75],
    "dusk": [0x2D3236, 0xFFFFFF, 0x2D3236, 0xB6F6F0, 0xA1BFDE, 0x212D3B, 0xA6A6A6, 0x70EBDE],
    "night-sky": [0x000000, 0xFFFFFF, 0x000000, 0xFFEE32, 0xD6B4FD, 0x2B2B2B, 0xA6A6A6, 0x8080FF],
    "custom": [0x0B1020, 0xF5F2E8, 0x141C33, 0xE2F4FF, 0xFFE066, 0x101010, 0x9AA4B2, 0x7CC6FE],
}

FIXED_CASES = tuple(FIXED_PALETTES.keys())
THEME_CASE_SLUGS = {"aquatic", "desert", "dusk", "night-sky"}

INIT_GROUP = "windows-forced-colors-tour-init"
STEP_GROUP = "windows-forced-colors-tour-step"
UNAVAILABLE_WARN = "could not follow system accessibility preferences: palette unavailable"

TRANSITION_STEPS = (
    ("second", True, True, 1, True),
    ("duplicate", True, False, 0, None),
    ("off", False, True, 1, False),
    ("first", True, True, 1, True),
)

FORBIDDEN_SUBSTRINGS = (
    "aquatic",
    "desert",
    "dusk",
    "night sky",
    "night-sky",
    "nightsky",
    "high contrast #",
    "high contrast black",
    "high contrast white",
    "accessibility.high_contrast",
    "theme.color_customizations",
    "control panel",
    "hkey_",
    "hkcu",
    ".theme",
    "ease of access themes",
)

FORBIDDEN_FIELD_KEYS = {
    "color",
    "colors",
    "palette",
    "rgb",
    "hex",
    "colorref",
    "theme_name",
    "scheme",
    "path",
    "file",
    "registry",
}

COLOR_LITERAL_RE = re.compile(
    r"(?:#[0-9a-f]{6}\b|0x[0-9a-f]{6}\b|\brgba?\s*\(|\bhsla?\s*\()",
    re.IGNORECASE,
)

SCOPED_TARGET_TOKENS = (
    "a11y_preferences",
    "forced_colors",
    "windows_forced_colors_tour",
    "yard_ui::colors",
    "yard_ui::theme_setting",
)


def load_json_arg(arg):
    if arg.startswith("base64:"):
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


def parse_theme_file(path):
    raw = Path(path).read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    elif raw.startswith(b"\xef\xbb\xbf"):
        text = raw.decode("utf-8-sig")
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")

    in_colors = False
    ini_values = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip().casefold()
            in_colors = section == r"control panel\colors"
            continue
        if in_colors and "=" in stripped:
            key, value = stripped.split("=", 1)
            ini_values[key.strip().casefold()] = value.strip()

    parsed = {}
    for role in ROLES:
        ini_key = THEME_INI_KEYS[role].casefold()
        if ini_key not in ini_values:
            continue
        parts = ini_values[ini_key].split()
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            rgb = [int(p) for p in parts]
            if all(0 <= c <= 255 for c in rgb):
                parsed[role] = rgb
    return parsed


def read_png(path):
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError(f"{path}: not a PNG image")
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
                raise AssertionError(f"{path}: unsupported PNG interlace={interlace}")
            if color_type == 3:
                if bit_depth not in (1, 2, 4, 8):
                    raise AssertionError(f"{path}: unsupported indexed PNG bit_depth={bit_depth}")
            elif bit_depth not in (8, 16):
                raise AssertionError(f"{path}: unsupported PNG bit_depth={bit_depth}")
        elif kind == b"PLTE":
            plte = [chunk[i:i + 3] for i in range(0, len(chunk), 3)]
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break
    samples_per_pixel = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if samples_per_pixel is None:
        raise AssertionError(f"{path}: unsupported PNG color_type={color_type}")
    if color_type == 3 and not plte:
        raise AssertionError(f"{path}: indexed PNG missing PLTE chunk")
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
            raise AssertionError(f"{path}: unsupported PNG filter {filt}")
        prev = row
        if color_type == 3:
            rgb = bytearray(width * 3)
            mask = (1 << bit_depth) - 1
            ppb = 8 // bit_depth
            for x in range(width):
                ci = (row[x // ppb] >> (8 - bit_depth * (1 + (x % ppb)))) & mask
                rgb[x * 3:x * 3 + 3] = plte[ci]
            rows.append(rgb)
        elif bit_depth == 16:
            rows.append(bytearray(row[0::2]))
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


def color_diff(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]))


def rgb_hex(rgb):
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def fixed_palette(slug):
    if slug not in FIXED_PALETTES:
        raise AssertionError(f"Unknown fixed palette {slug!r}; expected one of {sorted(FIXED_PALETTES)}")
    return {
        role: ((val >> 16) & 0xFF, (val >> 8) & 0xFF, val & 0xFF)
        for role, val in zip(ROLES, FIXED_PALETTES[slug])
    }


def load_palette(palette_spec):
    if isinstance(palette_spec, str) and palette_spec in FIXED_PALETTES:
        return fixed_palette(palette_spec)
    return load_palette_json(palette_spec)


def load_palette_json(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    palette = {}
    for role in ROLES:
        if role not in data:
            raise AssertionError(f"{path}: missing role {role!r}")
        value = data[role]
        if isinstance(value, str):
            text = value.lstrip("#")
            palette[role] = (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
        elif isinstance(value, list) and len(value) == 3:
            palette[role] = (int(value[0]), int(value[1]), int(value[2]))
        else:
            raise AssertionError(f"{path}: invalid color value for {role!r}: {value!r}")
    return palette


def find_swatch_boxes(width, height, channels, rows, border_rgb, scale=1.0,
                      band_top=0, band_bottom=None, border_tol=36):
    """Locate the eight WindowText-bordered swatch rectangles in reading order."""
    y0 = max(0, int(band_top))
    y1 = min(height, int(band_bottom) if band_bottom is not None else min(height, int(round(460 * scale))))
    x1 = min(width, int(round(780 * scale)))
    if y1 <= y0 or x1 <= 0:
        raise AssertionError(f"Empty swatch search band y=[{y0}, {y1}) x=[0, {x1}) in {width}x{height} image")

    min_w = max(16, int(round(18 * scale)))
    max_w = max(min_w + 4, int(round(52 * scale)))
    min_h = max(12, int(round(13 * scale)))
    max_h = max(min_h + 4, int(round(40 * scale)))

    # Build a compact binary mask for pixels matching the WindowText border color.
    mask = []
    for y in range(y0, y1):
        row_mask = bytearray(x1)
        for x in range(x1):
            if color_diff(pixel_rgb(rows, channels, x, y), border_rgb) <= border_tol:
                row_mask[x] = 1
        mask.append(row_mask)

    band_h = y1 - y0
    candidates = []
    for ry in range(band_h):
        row = mask[ry]
        x = 0
        while x < x1:
            if not row[x]:
                x += 1
                continue
            start = x
            while x < x1 and row[x]:
                x += 1
            w = x - start
            if not (min_w <= w <= max_w):
                continue
            # Require mostly non-border immediately above this horizontal run (outer top edge).
            if ry > 0 and sum(mask[ry - 1][start:start + w]) > w * 0.25:
                continue
            # Find the furthest matching bottom edge within [min_h, max_h] that forms a closed border box.
            best = None
            for h in range(min_h, min(max_h, band_h - ry) + 1):
                ratio = w / float(h)
                if not (0.90 <= ratio <= 1.85):
                    continue
                bottom_ry = ry + h - 1
                if sum(mask[bottom_ry][start:start + w]) < w * 0.88:
                    continue
                # Outer bottom edge: row immediately below must not be mostly border.
                if bottom_ry + 1 < band_h and sum(mask[bottom_ry + 1][start:start + w]) > w * 0.25:
                    continue
                left_hits = sum(mask[yy][start] for yy in range(ry, ry + h))
                right_hits = sum(mask[yy][start + w - 1] for yy in range(ry, ry + h))
                if left_hits < h * 0.88 or right_hits < h * 0.88:
                    continue
                # Outer left/right edges should not continue solidly into an adjacent border block.
                if start > 0 and sum(mask[yy][start - 1] for yy in range(ry, ry + h)) > h * 0.25:
                    continue
                if start + w < x1 and sum(mask[yy][start + w] for yy in range(ry, ry + h)) > h * 0.25:
                    continue
                best = (start, y0 + ry, w, h)
            if best is not None:
                candidates.append(best)

    # Deduplicate overlapping boxes (e.g. 2px borders at high DPI), keeping outermost box per cluster.
    candidates.sort(key=lambda b: b[2] * b[3], reverse=True)
    deduped = []
    for box in candidates:
        bx, by, bw, bh = box
        bcx, bcy = bx + bw / 2.0, by + bh / 2.0
        if any(abs(bcx - (ox + ow / 2.0)) < max(bw, ow) * 0.6
               and abs(bcy - (oy + oh / 2.0)) < max(bh, oh) * 0.6
               for ox, oy, ow, oh in deduped):
            continue
        deduped.append(box)

    # Sort into visual rows (top-to-bottom), then left-to-right within each row.
    deduped.sort(key=lambda b: (b[1], b[0]))
    grouped_rows = []
    for box in deduped:
        if grouped_rows and abs(box[1] - grouped_rows[-1][0][1]) <= max(10, box[3] // 2):
            grouped_rows[-1].append(box)
        else:
            grouped_rows.append([box])
    ordered = []
    for group in grouped_rows:
        group.sort(key=lambda b: b[0])
        ordered.extend(group)
    return ordered


def sample_box_interior(rows, channels, box, scale=1.0):
    x, y, w, h = box
    inset = max(3, int(round(3 * scale)))
    if w <= inset * 2 or h <= inset * 2:
        inset = max(1, min(w, h) // 4)
    rs, gs, bs = [], [], []
    pixels = []
    for py in range(y + inset, y + h - inset):
        for px in range(x + inset, x + w - inset):
            rgb = pixel_rgb(rows, channels, px, py)
            pixels.append(rgb)
            rs.append(rgb[0])
            gs.append(rgb[1])
            bs.append(rgb[2])
    if not pixels:
        raise AssertionError(f"Swatch box {box} has empty interior after inset {inset}")
    median = (int(statistics.median(rs)), int(statistics.median(gs)), int(statistics.median(bs)))
    uniform = sum(1 for rgb in pixels if color_diff(rgb, median) <= 10) / float(len(pixels))
    return median, uniform


def check_swatches(image_path, palette_path, scale=1.0, band_top=0, band_bottom=None, tol=8):
    palette = load_palette(palette_path)
    width, height, channels, rows = read_png(image_path)
    min_border_tol = max(12, min(36, color_diff(palette["Window"], palette["WindowText"]) // 3))
    boxes = find_swatch_boxes(
        width, height, channels, rows,
        border_rgb=palette["WindowText"],
        scale=scale,
        band_top=band_top,
        band_bottom=band_bottom,
        border_tol=min_border_tol,
    )
    if len(boxes) != 8:
        raise AssertionError(
            f"{Path(image_path).name}: expected 8 bordered swatches matching WindowText "
            f"{rgb_hex(palette['WindowText'])}, found {len(boxes)}: {boxes}"
        )

    mismatches = []
    summaries = []
    for role, box in zip(ROLES, boxes):
        expected = palette[role]
        actual, uniform = sample_box_interior(rows, channels, box, scale=scale)
        diff = color_diff(actual, expected)
        summaries.append(f"{role}={rgb_hex(actual)}(exp {rgb_hex(expected)},d={diff})")
        if uniform < 0.90:
            mismatches.append(f"{role} box {box} interior not solid (uniform={uniform:.2f})")
        if diff > tol:
            mismatches.append(
                f"{role} box {box}: expected {rgb_hex(expected)} +/-{tol}, got {rgb_hex(actual)} (diff={diff})"
            )

    # Verify card background outside the first swatch matches Window.
    fx, fy, fw, fh = boxes[0]
    bg_x = max(0, fx - max(4, int(round(5 * scale))))
    bg_y = min(height - 1, fy + fh // 2)
    bg_actual = pixel_rgb(rows, channels, bg_x, bg_y)
    bg_diff = color_diff(bg_actual, palette["Window"])
    if bg_diff > tol:
        mismatches.append(
            f"card background near first swatch ({bg_x},{bg_y}): expected Window "
            f"{rgb_hex(palette['Window'])} +/-{tol}, got {rgb_hex(bg_actual)} (diff={bg_diff})"
        )

    if mismatches:
        raise AssertionError(f"{Path(image_path).name} swatch check failed: " + "; ".join(mismatches))
    return f"{Path(image_path).name}: verified 8 swatches and Window background: " + ", ".join(summaries)


def check_region_colors(image_path, palette_path, rect, expected_roles, min_pixels=8, tol=12):
    palette = load_palette(palette_path)
    width, height, channels, rows = read_png(image_path)
    rx, ry, rw, rh = rect
    x0 = max(0, rx)
    y0 = max(0, ry)
    x1 = min(width, rx + rw)
    y1 = min(height, ry + rh)
    if x1 <= x0 or y1 <= y0:
        raise AssertionError(f"{Path(image_path).name}: empty region {rect} for {width}x{height} image")

    counts = {role: 0 for role in expected_roles}
    for y in range(y0, y1):
        for x in range(x0, x1):
            rgb = pixel_rgb(rows, channels, x, y)
            for role in expected_roles:
                if color_diff(rgb, palette[role]) <= tol:
                    counts[role] += 1

    missing = [f"{role}={counts[role]}<{min_pixels} ({rgb_hex(palette[role])})"
               for role in expected_roles if counts[role] < min_pixels]
    if missing:
        raise AssertionError(
            f"{Path(image_path).name} region {rect} missing expected role pixels: {', '.join(missing)}"
        )
    detail = ", ".join(f"{role}={counts[role]}px" for role in expected_roles)
    return f"{Path(image_path).name} region {rect} matched roles: {detail}"


CARD_FOOTER_TEXT = "Compare selection, disabled states, and unchanged image pixels."
CARD_REQUIRED_TEXT_BOXES = (
    "System palette",
    "Control fixtures",
    "Active system palette",
    "Checkbox",
    CARD_FOOTER_TEXT,
)

ATSPI_CARD_NODE_ROLES = (
    ("Windows forced colors", ("heading",)),
    ("System palette", ("heading",)),
    ("Active system palette", ("status bar", "label", "static")),
    ("Control fixtures", ("heading",)),
    ("Filled", ("push button",)),
    ("Switch", None),
    ("Checkbox", ("check box",)),
    (CARD_FOOTER_TEXT, ("status bar", "label", "static")),
    ("File", ("menu item",)),
)


def color_l2_sq(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def inspect_text_rect(
    rows,
    channels,
    width,
    height,
    rect,
    fg_rgb,
    bg_rgb,
    *,
    label="text",
    expected_fg="WindowText",
    expected_bg="Window",
    inset=0,
    trim_left=0,
    trim_bottom=0,
    tol=24,
    bg_tol=16,
    min_glyph_pixels=8,
    min_bg_dist=24,
    min_bg_ratio=0.25,
):
    rx, ry, rw, rh = rect
    x0 = max(0, int(rx) + int(inset) + int(trim_left))
    y0 = max(0, int(ry) + int(inset))
    x1 = min(width, int(rx) + int(rw) - int(inset))
    y1 = min(height, int(ry) + int(rh) - int(inset) - int(trim_bottom))
    if x1 <= x0 or y1 <= y0:
        raise AssertionError(
            f"{label}: empty text box after clip/trim from {rect} "
            f"(inset={inset}, trim_left={trim_left}, trim_bottom={trim_bottom}) in {width}x{height} image"
        )

    clipped = (x0, y0, x1 - x0, y1 - y0)
    pixels = [pixel_rgb(rows, channels, x, y) for y in range(y0, y1) for x in range(x0, x1)]
    total = len(pixels)
    bg_count = sum(1 for p in pixels if color_diff(p, bg_rgb) <= bg_tol)
    bg_ratio = bg_count / float(total)
    if bg_ratio < min_bg_ratio:
        raise AssertionError(
            f"{label} box {clipped}: background does not match {expected_bg} {rgb_hex(bg_rgb)} "
            f"(bg_ratio={bg_ratio:.2f} < {min_bg_ratio:.2f} within tol {bg_tol})"
        )

    non_bg = [p for p in pixels if color_diff(p, bg_rgb) > bg_tol]
    if len(non_bg) < min_glyph_pixels:
        raise AssertionError(
            f"{label} box {clipped}: glyphs missing or too close to {expected_bg} {rgb_hex(bg_rgb)} "
            f"(only {len(non_bg)}px > tol {bg_tol}, need >= {min_glyph_pixels}; "
            f"expected {expected_fg} {rgb_hex(fg_rgb)})"
        )

    # Sort non-background pixels by Euclidean distance from background so ClearType/subpixel
    # fringes do not tie with solid glyph cores, then take the component-wise median of the top k.
    by_dist = sorted(non_bg, key=lambda p: color_l2_sq(p, bg_rgb), reverse=True)
    top_k = by_dist[:min(5, len(by_dist))]
    glyph_rgb = (
        int(statistics.median(p[0] for p in top_k)),
        int(statistics.median(p[1] for p in top_k)),
        int(statistics.median(p[2] for p in top_k)),
    )

    bg_dist = color_diff(glyph_rgb, bg_rgb)
    if bg_dist <= min_bg_dist:
        raise AssertionError(
            f"{label} box {clipped}: glyph color {rgb_hex(glyph_rgb)} is within {bg_dist} <= {min_bg_dist} "
            f"of {expected_bg} {rgb_hex(bg_rgb)} (expected {expected_fg} {rgb_hex(fg_rgb)})"
        )

    fg_dist = color_diff(glyph_rgb, fg_rgb)
    if fg_dist > tol:
        raise AssertionError(
            f"{label} box {clipped}: expected {expected_fg} {rgb_hex(fg_rgb)} +/-{tol}, "
            f"got glyph color {rgb_hex(glyph_rgb)} (diff={fg_dist}, bg={rgb_hex(bg_rgb)})"
        )

    return (
        f"{label}={rgb_hex(glyph_rgb)}"
        f"(exp {expected_fg} {rgb_hex(fg_rgb)},d={fg_dist},px={len(non_bg)},bg={bg_ratio:.2f})"
    )


def check_text_box(
    image_path,
    palette_spec,
    rect,
    *,
    label="text",
    expected_fg="WindowText",
    expected_bg="Window",
    inset=0,
    trim_left=0,
    trim_bottom=0,
    tol=24,
    bg_tol=16,
    min_glyph_pixels=8,
    min_bg_dist=24,
    min_bg_ratio=0.25,
):
    palette = load_palette(palette_spec)
    width, height, channels, rows = read_png(image_path)
    summary = inspect_text_rect(
        rows,
        channels,
        width,
        height,
        rect,
        palette[expected_fg],
        palette[expected_bg],
        label=label,
        expected_fg=expected_fg,
        expected_bg=expected_bg,
        inset=inset,
        trim_left=trim_left,
        trim_bottom=trim_bottom,
        tol=tol,
        bg_tol=bg_tol,
        min_glyph_pixels=min_glyph_pixels,
        min_bg_dist=min_bg_dist,
        min_bg_ratio=min_bg_ratio,
    )
    return f"{Path(image_path).name}: verified text {summary}"


def swatch_label_boxes(swatch_boxes, width, height, scale=1.0, band_bottom=None):
    """Derive the 8 swatch label rectangles directly below the located swatch boxes."""
    grouped_rows = []
    for box in swatch_boxes:
        if grouped_rows and abs(box[1] - grouped_rows[-1][0][1]) <= max(10, box[3] // 2):
            grouped_rows[-1].append(box)
        else:
            grouped_rows.append([box])

    label_boxes = []
    gap_y = max(2, int(round(3 * scale)))
    label_h = max(22, int(round(28 * scale)))
    pad_x = max(2, int(round(2 * scale)))
    fallback_w = int(round(92 * scale))
    for r_idx, row_group in enumerate(grouped_rows):
        next_row_top = (
            min(b[1] for b in grouped_rows[r_idx + 1])
            if r_idx + 1 < len(grouped_rows)
            else None
        )
        for c_idx, (sx, sy, sw, sh) in enumerate(row_group):
            ly0 = sy + sh + gap_y
            ly1 = sy + sh + label_h
            if next_row_top is not None:
                ly1 = min(ly1, next_row_top - pad_x)
            if band_bottom is not None:
                ly1 = min(ly1, int(band_bottom))
            ly1 = min(ly1, height)
            lx0 = sx
            if c_idx + 1 < len(row_group):
                lx1 = row_group[c_idx + 1][0] - pad_x
            else:
                lx1 = min(width, sx + max(sw, fallback_w))
            label_boxes.append((lx0, ly0, max(0, lx1 - lx0), max(0, ly1 - ly0)))
    return label_boxes


def check_swatch_labels(
    image_path,
    palette_spec,
    *,
    scale=1.0,
    band_top=0,
    band_bottom=None,
    tol=24,
    bg_tol=16,
    min_glyph_pixels=8,
):
    palette = load_palette(palette_spec)
    width, height, channels, rows = read_png(image_path)
    min_border_tol = max(12, min(36, color_diff(palette["Window"], palette["WindowText"]) // 3))
    boxes = find_swatch_boxes(
        width,
        height,
        channels,
        rows,
        border_rgb=palette["WindowText"],
        scale=scale,
        band_top=band_top,
        band_bottom=band_bottom,
        border_tol=min_border_tol,
    )
    if len(boxes) != 8:
        raise AssertionError(
            f"{Path(image_path).name}: expected 8 bordered swatches matching WindowText "
            f"{rgb_hex(palette['WindowText'])}, found {len(boxes)}: {boxes}"
        )

    label_rects = swatch_label_boxes(boxes, width, height, scale=scale, band_bottom=band_bottom)
    failures = []
    summaries = []
    for role, rect in zip(ROLES, label_rects):
        try:
            summaries.append(
                inspect_text_rect(
                    rows,
                    channels,
                    width,
                    height,
                    rect,
                    palette["WindowText"],
                    palette["Window"],
                    label=f"swatch-label:{role}",
                    tol=tol,
                    bg_tol=bg_tol,
                    min_glyph_pixels=min_glyph_pixels,
                )
            )
        except AssertionError as err:
            failures.append(str(err))
    if failures:
        raise AssertionError(
            f"{Path(image_path).name} swatch label check failed: " + "; ".join(failures)
        )
    return f"{Path(image_path).name}: verified 8 swatch labels: " + ", ".join(summaries)


def load_boxes_map(boxes_path):
    raw = json.loads(Path(boxes_path).read_text(encoding="utf-8-sig"))
    boxes = raw["boxes"] if isinstance(raw, dict) and "boxes" in raw else raw
    if not isinstance(boxes, dict):
        raise AssertionError(f"{boxes_path}: expected JSON object of label -> [x, y, w, h]")
    parsed = {}
    for name, value in boxes.items():
        if isinstance(value, (list, tuple)) and len(value) == 4:
            parsed[name] = tuple(int(round(v)) for v in value)
        elif isinstance(value, dict) and all(k in value for k in ("x", "y", "w", "h")):
            parsed[name] = (
                int(round(value["x"])),
                int(round(value["y"])),
                int(round(value["w"])),
                int(round(value["h"])),
            )
    return parsed


def check_card_text(
    image_path,
    palette_spec,
    boxes_path,
    *,
    scale=1.0,
    tol=24,
    bg_tol=16,
    min_glyph_pixels=8,
    footer_image=None,
    footer_boxes=None,
):
    palette = load_palette(palette_spec)
    boxes_map = load_boxes_map(boxes_path)
    missing = [name for name in CARD_REQUIRED_TEXT_BOXES if name not in boxes_map]
    if missing:
        raise AssertionError(f"{boxes_path}: missing required card label boxes: {missing}")

    width, height, channels, rows = read_png(image_path)
    band_top = 0
    band_bottom = None
    if "Windows forced colors" in boxes_map and "Active system palette" in boxes_map:
        title_box = boxes_map["Windows forced colors"]
        status_box = boxes_map["Active system palette"]
        top_cand = max(0, title_box[1] + title_box[3])
        bot_cand = min(height, status_box[1])
        if bot_cand > top_cand + 20:
            band_top, band_bottom = top_cand, bot_cand

    min_border_tol = max(12, min(36, color_diff(palette["Window"], palette["WindowText"]) // 3))
    swatches = find_swatch_boxes(
        width,
        height,
        channels,
        rows,
        border_rgb=palette["WindowText"],
        scale=scale,
        band_top=band_top,
        band_bottom=band_bottom,
        border_tol=min_border_tol,
    )
    if len(swatches) != 8:
        raise AssertionError(
            f"{Path(image_path).name}: expected 8 bordered swatches for label lookup, "
            f"found {len(swatches)}: {swatches}"
        )

    failures = []
    summaries = []

    for role, rect in zip(ROLES, swatch_label_boxes(swatches, width, height, scale=scale, band_bottom=band_bottom)):
        try:
            summaries.append(
                inspect_text_rect(
                    rows,
                    channels,
                    width,
                    height,
                    rect,
                    palette["WindowText"],
                    palette["Window"],
                    label=f"swatch:{role}",
                    tol=tol,
                    bg_tol=bg_tol,
                    min_glyph_pixels=min_glyph_pixels,
                )
            )
        except AssertionError as err:
            failures.append(str(err))

    # SectionHeader includes a 1px WindowText Divider at the bottom; trim it off so only the
    # heading label glyphs are tested. Checkbox includes a 16px indicator + 6px gap on the left.
    heading_trim_bottom = max(5, int(round(5 * scale)))
    checkbox_trim_left = max(18, int(round(20 * scale)))
    specs = (
        ("System palette", 0, heading_trim_bottom),
        ("Control fixtures", 0, heading_trim_bottom),
        ("Active system palette", 0, 0),
        ("Checkbox", checkbox_trim_left, 0),
        (CARD_FOOTER_TEXT, 0, 0),
    )
    for name, trim_left, trim_bottom in specs:
        try:
            text_rows, text_channels, text_width, text_height, text_box = rows, channels, width, height, boxes_map[name]
            if name == CARD_FOOTER_TEXT and footer_image is not None:
                text_width,text_height,text_channels,text_rows = read_png(footer_image)
                text_box = load_boxes_map(footer_boxes)[name]
            summaries.append(
                inspect_text_rect(
                    text_rows,
                    text_channels,
                    text_width,
                    text_height,
                    text_box,
                    palette["WindowText"],
                    palette["Window"],
                    label=name,
                    trim_left=trim_left,
                    trim_bottom=trim_bottom,
                    tol=tol,
                    bg_tol=bg_tol,
                    min_glyph_pixels=min_glyph_pixels,
                )
            )
        except AssertionError as err:
            failures.append(str(err))

    if failures:
        raise AssertionError(
            f"{Path(image_path).name} card text check failed ({len(failures)} labels): "
            + "; ".join(failures)
        )
    return f"{Path(image_path).name}: verified {len(summaries)} card text labels as WindowText: " + ", ".join(summaries)


def find_resting_row(image_path, palette_spec, top, bottom, *, scale=1.0, tol=16):
    """Locate 'Resting row' directly beneath the Highlight-filled 'Selected row' in [top, bottom)."""
    palette = load_palette(palette_spec)
    width, height, channels, rows = read_png(image_path)
    y0 = max(0, int(round(top)))
    y1 = min(height, int(round(bottom)))
    x_limit = min(width, int(round(800 * scale)))
    if y1 <= y0 or x_limit <= 0:
        raise AssertionError(
            f"{Path(image_path).name}: empty row search band y=[{y0}, {y1}) in {width}x{height} image"
        )

    hl = palette["Highlight"]
    min_run = max(100, int(round(140 * scale)))
    min_h = max(10, int(round(12 * scale)))

    sel_band = None
    in_band = False
    band_y0 = 0
    band_x0 = x_limit
    band_x1 = 0
    for y in range(y0, y1):
        xs = [x for x in range(x_limit) if color_diff(pixel_rgb(rows, channels, x, y), hl) <= tol]
        if len(xs) >= min_run:
            if not in_band:
                in_band = True
                band_y0 = y
                band_x0 = xs[0]
                band_x1 = xs[-1]
            else:
                band_x0 = min(band_x0, xs[0])
                band_x1 = max(band_x1, xs[-1])
        elif in_band:
            if y - band_y0 >= min_h:
                sel_band = (band_x0, band_y0, band_x1 - band_x0 + 1, y - band_y0)
                break
            in_band = False
    if sel_band is None and in_band and (y1 - band_y0) >= min_h:
        sel_band = (band_x0, band_y0, band_x1 - band_x0 + 1, y1 - band_y0)
    if sel_band is None:
        raise AssertionError(
            f"{Path(image_path).name}: could not locate Highlight-filled Selected row "
            f"({rgb_hex(hl)}) in y=[{y0}, {y1})"
        )

    sx, sy, sw, sh = sel_band
    after_sel = sy + sh
    avail_h = y1 - after_sel
    if avail_h < min_h:
        raise AssertionError(
            f"{Path(image_path).name}: no room for Resting row below Selected row {sel_band} "
            f"before y={y1}"
        )
    mid_y = (after_sel + y1) // 2
    rest_y = max(after_sel + max(2, int(round(2 * scale))), mid_y - sh // 2)
    rest_h = min(sh, y1 - rest_y)
    if rest_h < min_h:
        rest_y = after_sel + 1
        rest_h = max(min_h, y1 - rest_y - 1)
    rest_rect = [sx, rest_y, sw, rest_h]
    hover_point = [sx + sw // 2, rest_y + rest_h // 2]
    return {
        "selected_rect": list(sel_band),
        "resting_rect": rest_rect,
        "hover_point": hover_point,
    }


def check_resting_row(
    image_path,
    palette_spec,
    rect,
    *,
    scale=1.0,
    tol=16,
    text_tol=24,
    min_window_ratio=0.70,
    max_highlight_ratio=0.10,
):
    """Verify hovered 'Resting row' keeps Window background (never Highlight) and WindowText glyphs."""
    palette = load_palette(palette_spec)
    width, height, channels, rows = read_png(image_path)
    rx, ry, rw, rh = rect
    inset = max(3, int(round(3 * scale)))
    x0 = max(0, int(rx) + inset)
    y0 = max(0, int(ry) + inset)
    x1 = min(width, int(rx) + int(rw) - inset)
    y1 = min(height, int(ry) + int(rh) - inset)
    if x1 <= x0 or y1 <= y0:
        raise AssertionError(f"{Path(image_path).name}: empty Resting row interior for {rect} (inset={inset})")

    win_rgb = palette["Window"]
    hl_rgb = palette["Highlight"]
    wt_rgb = palette["WindowText"]
    pixels = [pixel_rgb(rows, channels, x, y) for y in range(y0, y1) for x in range(x0, x1)]
    total = float(len(pixels))
    win_ratio = sum(1 for p in pixels if color_diff(p, win_rgb) <= tol) / total
    hl_ratio = sum(1 for p in pixels if color_diff(p, hl_rgb) <= tol) / total

    errors = []
    if hl_ratio > max_highlight_ratio:
        errors.append(
            f"filled with Highlight {rgb_hex(hl_rgb)} ({hl_ratio:.2f} > {max_highlight_ratio:.2f})"
        )
    if win_ratio < min_window_ratio:
        errors.append(
            f"background did not stay Window {rgb_hex(win_rgb)} ({win_ratio:.2f} < {min_window_ratio:.2f})"
        )
    try:
        text_summary = inspect_text_rect(
            rows,
            channels,
            width,
            height,
            rect,
            wt_rgb,
            win_rgb,
            label="Resting row",
            inset=inset,
            tol=text_tol,
            bg_tol=tol,
        )
    except AssertionError as err:
        errors.append(str(err))
        text_summary = ""

    if errors:
        raise AssertionError(
            f"{Path(image_path).name} hovered Resting row {rect} failed: " + "; ".join(errors)
        )
    return (
        f"{Path(image_path).name}: hovered Resting row {rect} kept Window background "
        f"(Window={win_ratio:.2f}, Highlight={hl_ratio:.2f}; {text_summary})"
    )


def x11_window_box(wid):
    try:
        out = subprocess.check_output(
            ["xwininfo", "-id", str(wid)],
            encoding="utf-8",
            stderr=subprocess.DEVNULL,
            timeout=4,
        )
        vals = {}
        for line in out.splitlines():
            s = line.strip()
            if s.startswith("Absolute upper-left X:"):
                vals["x"] = int(s.split(":", 1)[1].strip())
            elif s.startswith("Absolute upper-left Y:"):
                vals["y"] = int(s.split(":", 1)[1].strip())
            elif s.startswith("Width:"):
                vals["w"] = int(s.split(":", 1)[1].strip())
            elif s.startswith("Height:"):
                vals["h"] = int(s.split(":", 1)[1].strip())
        if len(vals) == 4 and vals["w"] > 0 and vals["h"] > 0:
            return vals
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    out = subprocess.check_output(
        ["xdotool", "getwindowgeometry", "--shell", str(wid)],
        encoding="utf-8",
        stderr=subprocess.DEVNULL,
        timeout=4,
    )
    vals = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            if k in ("X", "Y", "WIDTH", "HEIGHT"):
                vals[k] = int(v.strip())
    if len(vals) != 4 or vals["WIDTH"] <= 0 or vals["HEIGHT"] <= 0:
        raise AssertionError(f"Could not read X11 window geometry for wid={wid}")
    return {"x": vals["X"], "y": vals["Y"], "w": vals["WIDTH"], "h": vals["HEIGHT"]}


def atspi_card_boxes(pid, wid, timeout=10.0):
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib

    Atspi.init()
    win_box = x11_window_box(wid)
    deadline = time.monotonic() + timeout
    last_found = {}
    seen = set()
    while time.monotonic() < deadline:
        found = {}
        desktop = Atspi.get_desktop(0)
        if desktop is not None:
            for i in range(desktop.get_child_count()):
                app = desktop.get_child_at_index(i)
                if app is None:
                    continue
                try:
                    if app.get_process_id() != pid:
                        continue
                except GLib.Error:
                    continue
                stack = [app]
                while stack:
                    node = stack.pop()
                    try:
                        name = node.get_name() or ""
                        role = node.get_role_name() or ""
                        if name:
                            seen.add((role, name))
                        comp = node.get_component_iface()
                        if comp is not None and name:
                            ext = comp.get_extents(Atspi.CoordType.WINDOW)
                            if ext.width > 0 and ext.height > 0:
                                for want_name, want_roles in ATSPI_CARD_NODE_ROLES:
                                    if name == want_name and want_name not in found:
                                        if want_roles is None or role in want_roles:
                                            found[want_name] = [ext.x, ext.y, ext.width, ext.height]
                        count = node.get_child_count()
                        for idx in range(count - 1, -1, -1):
                            child = node.get_child_at_index(idx)
                            if child is not None:
                                stack.append(child)
                    except GLib.Error:
                        continue
        last_found = found
        if all(name in found for name, _ in ATSPI_CARD_NODE_ROLES):
            return {"window": win_box, "boxes": found}
        time.sleep(0.15)
    missing = [name for name, _ in ATSPI_CARD_NODE_ROLES if name not in last_found]
    raise AssertionError(
        f"Timed out waiting for AT-SPI card boxes for pid={pid}; missing={missing}; "
        f"seen={sorted(seen)[:60]}"
    )


def atspi_wait_menu(pid, state, timeout=8.0):
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi, GLib

    Atspi.init()
    want_open = state == "open"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        any_nodes = False
        menu_found = False
        desktop = Atspi.get_desktop(0)
        if desktop is not None:
            for i in range(desktop.get_child_count()):
                app = desktop.get_child_at_index(i)
                if app is None:
                    continue
                try:
                    if app.get_process_id() != pid:
                        continue
                except GLib.Error:
                    continue
                stack = [app]
                while stack:
                    node = stack.pop()
                    try:
                        any_nodes = True
                        if (node.get_role_name() or "") == "menu":
                            menu_found = True
                            break
                        count = node.get_child_count()
                        for idx in range(count - 1, -1, -1):
                            child = node.get_child_at_index(idx)
                            if child is not None:
                                stack.append(child)
                    except GLib.Error:
                        continue
                if menu_found:
                    break
        if any_nodes and menu_found == want_open:
            return f"AT-SPI menu state is {state} for pid={pid}"
        time.sleep(0.1)
    raise AssertionError(f"Timed out waiting for AT-SPI menu state={state!r} for pid={pid}")


def read_trace_records(trace_path):
    _scripts = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts not in sys.path:
        sys.path.insert(0, _scripts)
    from logs import iter_lifecycle_lines
    records = []
    for raw in iter_lifecycle_lines(trace_path):
        if not raw.strip():
            continue
        try:
            records.append(json.loads(raw))
        except json.JSONDecodeError:
            break  # Live writer may be mid-line.
    return records


def is_descendant(groups, child_id, ancestor_id):
    current = child_id
    seen = set()
    while current is not None and current not in seen:
        if current == ancestor_id:
            return True
        seen.add(current)
        group = groups.get(current)
        current = group.get("parent") if group else None
    return False


def is_palette_read_line(row):
    if row.get("kind") != "line":
        return False
    fields = row.get("fields", {})
    return "available" in fields and "changed" in fields


def wait_step_end(home, case, step, after=0, timeout=15):
    trace_path = Path(home) / "logs/lifecycle.jsonl"
    deadline = time.monotonic() + timeout
    while True:
        records = read_trace_records(trace_path)
        started = {}
        for idx, row in enumerate(records, 1):
            if row.get("kind") == "group-start" and idx > after:
                if row.get("name") == STEP_GROUP and row.get("fields") == {"case": case, "step": step}:
                    started[row["id"]] = idx
            elif row.get("kind") == "group-end" and row.get("id") in started:
                if row.get("outcome") == "success":
                    return f"Completed {STEP_GROUP} case={case} step={step} (id={row['id']})"
                raise AssertionError(f"{STEP_GROUP} {step} ended with outcome={row.get('outcome')!r}")
        if time.monotonic() >= deadline:
            raise AssertionError(f"Timed out waiting for {STEP_GROUP} case={case} step={step} after line {after}")
        time.sleep(0.15)


def wait_live_step(home, after, available, forced_colors, timeout=15):
    trace_path = Path(home) / "logs/lifecycle.jsonl"
    deadline = time.monotonic() + timeout
    while True:
        records = read_trace_records(trace_path)
        groups = {r["id"]: r for r in records if r.get("kind") == "group-start"}
        starts = {r["id"]: idx for idx, r in enumerate(records, 1) if r.get("kind") == "group-start"}

        reads = []
        applies = []
        snapshots = []
        for idx, row in enumerate(records, 1):
            if idx <= after:
                continue
            if row.get("kind") == "line" and is_palette_read_line(row):
                grp = groups.get(row.get("group"))
                fields = row.get("fields", {})
                if (grp and grp.get("name") == "a11y-preferences"
                        and grp.get("fields", {}).get("source") == "windows"
                        and starts.get(grp["id"], 0) > after
                        and fields.get("trigger") == "notification"
                        and fields.get("available") is available
                        and fields.get("changed") is True):
                    reads.append(row)
            elif row.get("kind") == "group-start":
                if row.get("name") == "a11y-apply":
                    applies.append(row)
                elif row.get("name") == "color-snapshot":
                    snapshots.append(row)

        if (reads and applies and snapshots
                and applies[-1].get("fields", {}).get("forced_colors") is forced_colors
                and snapshots[-1].get("fields", {}).get("forced_colors") is forced_colors):
            return (
                f"Observed live notification palette read (available={available}, changed=True), "
                f"a11y-apply forced_colors={forced_colors}, color-snapshot forced_colors={forced_colors}"
            )
        if time.monotonic() >= deadline:
            raise AssertionError(
                f"Timed out waiting for live step after line {after} "
                f"(want available={available}, forced_colors={forced_colors}; "
                f"reads={len(reads)}, applies={applies[-3:]}, snapshots={snapshots[-3:]})"
            )
        time.sleep(0.2)


def rgb_to_colorref(rgb_int):
    r = (rgb_int >> 16) & 0xFF
    g = (rgb_int >> 8) & 0xFF
    b = rgb_int & 0xFF
    return r | (g << 8) | (b << 16)


def color_patterns(rgb_int):
    if rgb_int == 0:
        return [
            ("#000000", re.compile(r"#000000\b", re.IGNORECASE)),
            ("0x000000", re.compile(r"\b0x000000\b", re.IGNORECASE)),
        ]
    raw = rgb_to_colorref(rgb_int)
    hex_forms = list(dict.fromkeys([f"{rgb_int:06x}", f"{raw:06x}"]))
    patterns = [
        (form, re.compile(r"(?<![0-9a-f])" + re.escape(form) + r"(?![0-9a-f])", re.IGNORECASE))
        for form in hex_forms
    ]
    for value in dict.fromkeys([raw, rgb_int]):
        if value >= 0x10000:
            dec = str(value)
            patterns.append((dec, re.compile(r"(?<!\d)" + re.escape(dec) + r"(?!\d)")))
    return patterns


def is_scoped_group_name(name):
    return (
        name.startswith("a11y-")
        or name == "color-snapshot"
        or name.startswith("windows-forced-colors-tour")
    )


def is_scoped_target(target):
    return any(tok in target for tok in SCOPED_TARGET_TOKENS)


def check_logs(tour_case, home, os_name=None, extra_palette_paths=()):
    from logs import diagnostic_paths as shared_diagnostic_paths, lifecycle_paths
    from results import diagnostic_check

    home = Path(home)
    logs_dir = home / "logs"
    trace_path = logs_dir / "lifecycle.jsonl"
    assert lifecycle_paths(logs_dir), f"Missing {trace_path}"
    diagnostic_paths = shared_diagnostic_paths(logs_dir)
    assert diagnostic_paths, f"Missing yard.log in {logs_dir}"

    resolved_os = os_name or ("windows" if sys.platform.startswith("win") else "linux")
    case_dir_name = f"forced-colors-{tour_case}"
    detail, failed, _, restarts, _ = diagnostic_check(
        case_dir_name, resolved_os, None, (), check_trace_errors=True, home=home,
    )
    assert not failed and not restarts, detail

    records = read_trace_records(trace_path)
    groups = {r["id"]: r for r in records if r.get("kind") == "group-start"}
    record_index = {id(r): idx for idx, r in enumerate(records, 1)}

    def groups_named(name):
        return [r for r in records if r.get("kind") == "group-start" and r.get("name") == name]

    # 1. Tour init group with exact fixed `case` field only.
    inits = groups_named(INIT_GROUP)
    assert len(inits) in (1, 2), f"{tour_case}: expected initial and optional case-click init, found {len(inits)}"
    assert all(r.get("fields") == {"case": tour_case} for r in inits), "Case click rebuilt a different fixture"
    if len(inits)==2:
        assert any(r.get('fields')=={'tour':'windows_forced_colors_tour','case':tour_case}
                   for r in groups_named('tour-case')), 'Second init requires an explicit same-case click'
    init_group = inits[0]
    init_idx = record_index[id(init_group)]
    assert set(init_group.get("fields", {}).keys()) == {"case"}, (
        f"{tour_case}: {INIT_GROUP} must carry only fixed `case` field: {init_group}"
    )
    assert init_group["fields"]["case"] == tour_case, (
        f"{tour_case}: {INIT_GROUP} case mismatch: {init_group['fields']}"
    )

    # 2. Every palette-read line belongs to a11y-preferences, DEBUG, exact 3 fixed fields.
    palette_reads = [r for r in records if is_palette_read_line(r)]
    assert palette_reads, f"{tour_case}: missing palette-read debug line in lifecycle.jsonl"
    for row in palette_reads:
        grp = groups.get(row.get("group"))
        assert grp and grp.get("name") == "a11y-preferences", (
            f"{tour_case}: palette read outside a11y-preferences: {row}"
        )
        assert row.get("level") == "DEBUG", f"{tour_case}: palette read must be DEBUG: {row}"
        fields = row.get("fields", {})
        assert set(fields.keys()) == {"trigger", "available", "changed"}, (
            f"{tour_case}: palette read must have exact fields trigger/available/changed: {row}"
        )
        assert fields["trigger"] in ("startup", "notification"), f"{tour_case}: bad trigger: {row}"
        assert isinstance(fields["available"], bool) and isinstance(fields["changed"], bool), (
            f"{tour_case}: non-bool available/changed: {row}"
        )

    applies = groups_named("a11y-apply")
    snapshots = groups_named("color-snapshot")
    assert applies, f"{tour_case}: missing a11y-apply group"
    assert snapshots, f"{tour_case}: missing color-snapshot group"

    def in_shutdown_tour_stop(group_id):
        current = group_id
        seen = set()
        while current is not None and current not in seen:
            seen.add(current)
            grp = groups.get(current)
            if not grp:
                break
            if (
                grp.get("name") == "tour-stop"
                and grp.get("fields", {}).get("tour") == "windows_forced_colors_tour"
                and grp.get("fields", {}).get("reason") in ("close", "quit")
            ):
                return True
            current = grp.get("parent")
        return False

    active_applies = [g for g in applies if not in_shutdown_tour_stop(g["id"])]
    active_snapshots = [g for g in snapshots if not in_shutdown_tour_stop(g["id"])]
    shutdown_applies = [g for g in applies if in_shutdown_tour_stop(g["id"])]
    shutdown_snapshots = [g for g in snapshots if in_shutdown_tour_stop(g["id"])]

    # 3. Case-specific group/count assertions.
    if tour_case in FIXED_CASES:
        fixture_reads = [
            r for r in palette_reads
            if record_index[id(groups[r["group"]])] > init_idx
            and groups[r["group"]].get("fields", {}).get("source") == "test"
            and r["fields"].get("trigger") in ("startup", "notification")
            and r["fields"].get("available") is True
            and r["fields"].get("changed") is True
        ]
        assert fixture_reads, (
            f"{tour_case}: missing test-fixture palette read (available=True, changed=True) after {INIT_GROUP}: {palette_reads}"
        )
        pref_id = fixture_reads[-1]["group"]
        pref_applies = [g for g in applies if is_descendant(groups, g["id"], pref_id)]
        pref_snapshots = [g for g in snapshots if is_descendant(groups, g["id"], pref_id)]
        assert pref_applies and pref_applies[-1]["fields"].get("forced_colors") is True, (
            f"{tour_case}: expected a11y-apply forced_colors=True under fixture a11y-preferences: {pref_applies}"
        )
        assert pref_snapshots and pref_snapshots[-1]["fields"].get("forced_colors") is True, (
            f"{tour_case}: expected color-snapshot forced_colors=True under fixture a11y-preferences: {pref_snapshots}"
        )
        assert active_applies and active_applies[-1]["fields"].get("forced_colors") is True, (
            f"{tour_case}: last active a11y-apply: {active_applies[-1] if active_applies else None}"
        )
        assert active_snapshots and active_snapshots[-1]["fields"].get("forced_colors") is True, (
            f"{tour_case}: last active color-snapshot: {active_snapshots[-1] if active_snapshots else None}"
        )
        if shutdown_applies:
            assert shutdown_applies[-1]["fields"].get("forced_colors") is False, (
                f"{tour_case}: shutdown tour-stop did not clear forced_colors: {shutdown_applies[-1]}"
            )
        if shutdown_snapshots:
            assert shutdown_snapshots[-1]["fields"].get("forced_colors") is False, (
                f"{tour_case}: shutdown tour-stop snapshot kept forced_colors: {shutdown_snapshots[-1]}"
            )

    elif tour_case == "unavailable":
        fixture_reads = [
            r for r in palette_reads
            if record_index[id(groups[r["group"]])] > init_idx
            and groups[r["group"]].get("fields", {}).get("source") == "test"
            and r["fields"].get("trigger") in ("startup", "notification")
            and r["fields"].get("available") is False
            and r["fields"].get("changed") is False
        ]
        assert fixture_reads, (
            f"unavailable: missing test-fixture palette read (available=False, changed=False) after {INIT_GROUP}: {palette_reads}"
        )
        pref_id = fixture_reads[-1]["group"]
        pref_applies = [g for g in applies if is_descendant(groups, g["id"], pref_id)]
        pref_snapshots = [g for g in snapshots if is_descendant(groups, g["id"], pref_id)]
        assert pref_applies and pref_applies[-1]["fields"].get("forced_colors") is False, (
            f"unavailable: expected a11y-apply forced_colors=False under fixture a11y-preferences: {pref_applies}"
        )
        assert pref_applies[-1]["fields"].get("high_contrast") is True, (
            f"unavailable: expected high_contrast=True fallback under fixture a11y-preferences: {pref_applies[-1]}"
        )
        assert pref_snapshots and pref_snapshots[-1]["fields"].get("forced_colors") is False, (
            f"unavailable: expected color-snapshot forced_colors=False under fixture a11y-preferences: {pref_snapshots}"
        )
        assert "high contrast" in str(pref_snapshots[-1]["fields"].get("theme", "")).casefold(), (
            f"unavailable: expected bundled high-contrast theme under fixture a11y-preferences: {pref_snapshots[-1]}"
        )
        assert active_applies and active_applies[-1]["fields"].get("forced_colors") is False, (
            f"unavailable: last active a11y-apply: {active_applies[-1] if active_applies else None}"
        )
        assert active_applies[-1]["fields"].get("high_contrast") is True, (
            f"unavailable: last active a11y-apply high_contrast: {active_applies[-1]}"
        )
        assert active_snapshots and active_snapshots[-1]["fields"].get("forced_colors") is False, (
            f"unavailable: last active color-snapshot: {active_snapshots[-1] if active_snapshots else None}"
        )
        assert "high contrast" in str(active_snapshots[-1]["fields"].get("theme", "")).casefold(), (
            f"unavailable: last active color-snapshot theme: {active_snapshots[-1]}"
        )
        if shutdown_applies:
            assert shutdown_applies[-1]["fields"].get("forced_colors") is False, (
                f"unavailable: shutdown tour-stop set forced_colors: {shutdown_applies[-1]}"
            )

    elif tour_case == "transition":
        step_groups = groups_named(STEP_GROUP)
        assert len(step_groups) == len(TRANSITION_STEPS), (
            f"transition: expected {len(TRANSITION_STEPS)} {STEP_GROUP} groups, found {len(step_groups)}: {step_groups}"
        )
        for step_group, (step, exp_avail, exp_changed, exp_applies, exp_fc) in zip(step_groups, TRANSITION_STEPS):
            assert set(step_group.get("fields", {}).keys()) == {"case", "step"}, (
                f"transition/{step}: unexpected fields on {STEP_GROUP}: {step_group}"
            )
            assert step_group["fields"] == {"case": "transition", "step": step}, (
                f"transition: expected step {step!r}, got {step_group['fields']}"
            )
            step_prefs = [
                g for g in groups_named("a11y-preferences")
                if is_descendant(groups, g["id"], step_group["id"])
            ]
            assert len(step_prefs) == 1, f"transition/{step}: expected 1 a11y-preferences, got {step_prefs}"
            step_reads = [
                r for r in palette_reads
                if is_descendant(groups, r.get("group"), step_group["id"])
            ]
            assert len(step_reads) == 1, f"transition/{step}: expected 1 palette read, got {step_reads}"
            assert step_reads[0]["fields"] == {
                "trigger": "notification",
                "available": exp_avail,
                "changed": exp_changed,
            }, f"transition/{step}: unexpected palette read fields: {step_reads[0]}"
            step_applies = [
                g for g in applies
                if is_descendant(groups, g["id"], step_group["id"])
            ]
            step_snapshots = [
                g for g in snapshots
                if is_descendant(groups, g["id"], step_group["id"])
            ]
            assert len(step_applies) == exp_applies, (
                f"transition/{step}: expected {exp_applies} a11y-apply, got {len(step_applies)}: {step_applies}"
            )
            assert len(step_snapshots) == exp_applies, (
                f"transition/{step}: expected {exp_applies} color-snapshot, got {len(step_snapshots)}: {step_snapshots}"
            )
            if exp_fc is not None:
                assert step_applies[0]["fields"].get("forced_colors") is exp_fc, (
                    f"transition/{step}: wrong a11y-apply forced_colors: {step_applies[0]}"
                )
                assert step_snapshots[0]["fields"].get("forced_colors") is exp_fc, (
                    f"transition/{step}: wrong color-snapshot forced_colors: {step_snapshots[0]}"
                )

    elif tour_case == "live":
        win_reads = [
            r for r in palette_reads
            if groups.get(r.get("group"), {}).get("fields", {}).get("source") == "windows"
        ]
        assert any(r["fields"]["trigger"] == "startup" for r in win_reads), (
            f"live: missing startup windows palette read: {win_reads}"
        )
        notif_on = [
            r for r in win_reads
            if r["fields"]["trigger"] == "notification"
            and r["fields"]["available"] is True
            and r["fields"]["changed"] is True
        ]
        notif_off = [
            r for r in win_reads
            if r["fields"]["trigger"] == "notification"
            and r["fields"]["available"] is False
            and r["fields"]["changed"] is True
        ]
        assert len(notif_on) >= 4, (
            f"live: expected >= 4 notification palette reads (available=True, changed=True) "
            f"for the 4 contrast themes, found {len(notif_on)}: {win_reads}"
        )
        assert len(notif_off) >= 1, (
            f"live: expected >= 1 notification palette read (available=False, changed=True) "
            f"when returning to none, found {len(notif_off)}: {win_reads}"
        )
        assert applies[-1]["fields"].get("forced_colors") is False, (
            f"live: expected final a11y-apply forced_colors=False after returning to none: {applies[-1]}"
        )
        assert snapshots[-1]["fields"].get("forced_colors") is False, (
            f"live: expected final color-snapshot forced_colors=False after returning to none: {snapshots[-1]}"
        )
    else:
        raise AssertionError(f"Unknown tour case {tour_case!r}")

    # 4. WARN checks across scoped trace records and yard.log*.
    def in_scope_group(group_id):
        current = group_id
        seen = set()
        while current is not None and current not in seen:
            seen.add(current)
            grp = groups.get(current)
            if not grp:
                break
            if is_scoped_group_name(grp.get("name", "")):
                return True
            current = grp.get("parent")
        return False

    scoped_trace_warns = []
    for row in records:
        if row.get("kind") != "line" or row.get("level") != "WARN":
            continue
        if in_scope_group(row.get("group")) or is_scoped_target(row.get("target", "")):
            scoped_trace_warns.append(row)

    scoped_diag_warns = []
    for path in diagnostic_paths:
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            match = re.match(r"^\S+\s+(WARN)\s+\[([^]]+)\]\s+(.*)$", line)
            if not match:
                continue
            _, target, message = match.groups()
            if (is_scoped_target(target)
                    or "accessibility preferences" in message.casefold()
                    or "forced colors" in message.casefold()):
                scoped_diag_warns.append((path.name, target, message))

    if tour_case == "unavailable":
        assert len(scoped_trace_warns) == 1 and scoped_trace_warns[0].get("message") == UNAVAILABLE_WARN, (
            f"unavailable: expected 1 handled WARN {UNAVAILABLE_WARN!r} in trace, got {scoped_trace_warns}"
        )
        assert len(scoped_diag_warns) == 1 and scoped_diag_warns[0][2] == UNAVAILABLE_WARN, (
            f"unavailable: expected 1 handled WARN {UNAVAILABLE_WARN!r} in yard.log, got {scoped_diag_warns}"
        )
    else:
        assert not scoped_trace_warns, f"{tour_case}: unexpected scoped trace WARN(s): {scoped_trace_warns}"
        assert not scoped_diag_warns, f"{tour_case}: unexpected scoped yard.log WARN(s): {scoped_diag_warns}"

    # 5. Privacy checks: no color value, contrast theme name, or path in any log line.
    palettes_to_check = list(FIXED_PALETTES.values())
    for extra_path in extra_palette_paths:
        pal = load_palette_json(extra_path)
        palettes_to_check.append([
            (pal[role][0] << 16) | (pal[role][1] << 8) | pal[role][2]
            for role in ROLES
        ])
    color_checks = []
    seen_forms = set()
    for roles in palettes_to_check:
        for rgb_int in roles:
            for form, pattern in color_patterns(rgb_int):
                key = (rgb_int, form.lower())
                if key not in seen_forms:
                    seen_forms.add(key)
                    color_checks.append((rgb_int, form.lower(), pattern))

    allowed_init_slug = tour_case if tour_case in THEME_CASE_SLUGS else None

    all_entries = []
    scoped_entries = []
    for row in records:
        kind = row.get("kind")
        if kind == "group-start":
            name = row.get("name", "")
            fields = dict(row.get("fields", {}))
            if is_scoped_group_name(name):
                bad_keys = FORBIDDEN_FIELD_KEYS.intersection(fields.keys())
                assert not bad_keys, f"{tour_case}: forbidden field key(s) {sorted(bad_keys)} in {name}"
            scrubbed = dict(fields)
            if name == INIT_GROUP and allowed_init_slug and scrubbed.get("case") == allowed_init_slug:
                scrubbed.pop("case", None)
            elif (
                name == "tour-case"
                and allowed_init_slug
                and scrubbed.get("tour") == "windows_forced_colors_tour"
                and scrubbed.get("case") == allowed_init_slug
            ):
                scrubbed.pop("case", None)
            elif name == "tab-click" and allowed_init_slug and scrubbed.get("id") == allowed_init_slug:
                scrubbed.pop("id", None)
            entry = f"group {name} {json.dumps(scrubbed, sort_keys=True)}".lower()
            all_entries.append(("lifecycle.jsonl", entry))
            if is_scoped_group_name(name):
                scoped_entries.append(("lifecycle.jsonl", entry))
        elif kind == "line":
            fields = row.get("fields", {})
            target = row.get("target", "")
            message = row.get("message", "")
            scoped = in_scope_group(row.get("group")) or is_scoped_target(target)
            if scoped:
                bad_keys = FORBIDDEN_FIELD_KEYS.intersection(fields.keys())
                assert not bad_keys, f"{tour_case}: forbidden field key(s) {sorted(bad_keys)} in {row}"
            entry = f"line [{target}] {message} {json.dumps(fields, sort_keys=True)}".lower()
            all_entries.append(("lifecycle.jsonl", entry))
            if scoped:
                scoped_entries.append(("lifecycle.jsonl", entry))

    for path in diagnostic_paths:
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            stripped = re.sub(r"^\S+\s+(?:TRACE|DEBUG|INFO|WARN|ERROR)\s+", "", line)
            low = stripped.lower()
            all_entries.append((path.name, low))
            scoped_entries.append((path.name, low))

    for stream_name in ("stdout.log", "stderr.log"):
        stream_path = home.parent / stream_name
        if not stream_path.is_file():
            continue
        for line in stream_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            stripped = re.sub(r"^\s*\d+(?:\.\d+)?s\s+", "", line)
            if allowed_init_slug:
                stripped = stripped.replace(
                    f"{INIT_GROUP}{{case={allowed_init_slug}}}",
                    f"{INIT_GROUP}{{}}",
                )
                stripped = stripped.replace(
                    f"tour-case{{tour=windows_forced_colors_tour, case={allowed_init_slug}}}",
                    "tour-case{tour=windows_forced_colors_tour}",
                )
                stripped = stripped.replace(
                    f"tab-click{{id={allowed_init_slug}}}",
                    "tab-click{}",
                )
            low = stripped.lower()
            all_entries.append((stream_name, low))
            if any(tok in low for tok in ("a11y-", "color-snapshot", "windows-forced-colors-tour", *SCOPED_TARGET_TOKENS)):
                scoped_entries.append((stream_name, low))

    leaks = []
    for source_name, entry in all_entries:
        for rgb_int, form, pattern in color_checks:
            if pattern.search(entry):
                leaks.append(f"{source_name}: color {rgb_int:06x} ({form}): {entry[:160]}")
    for source_name, entry in scoped_entries:
        if COLOR_LITERAL_RE.search(entry):
            leaks.append(f"{source_name}: color literal in scoped entry: {entry[:160]}")
        for needle in FORBIDDEN_SUBSTRINGS:
            if needle in entry:
                leaks.append(f"{source_name}: forbidden token {needle!r}: {entry[:160]}")

    assert not leaks, f"{tour_case}: log privacy violations:\n" + "\n".join(leaks[:10])
    return f"Verified windows-forced-colors logs and privacy for {tour_case} ({resolved_os})."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    ws = sub.add_parser("write-settings")
    ws.add_argument("home", type=Path)
    ws.add_argument("payload")

    pt = sub.add_parser("parse-theme-file")
    pt.add_argument("path", type=Path)

    wse = sub.add_parser("wait-step-end")
    wse.add_argument("home", type=Path)
    wse.add_argument("--case", required=True)
    wse.add_argument("--step", required=True)
    wse.add_argument("--after", type=int, default=0)
    wse.add_argument("--timeout", type=float, default=15.0)

    wls = sub.add_parser("wait-live-step")
    wls.add_argument("home", type=Path)
    wls.add_argument("--after", type=int, default=0)
    wls.add_argument("--available", choices=["true", "false"], required=True)
    wls.add_argument("--forced-colors", choices=["true", "false"], required=True)
    wls.add_argument("--timeout", type=float, default=15.0)

    cs = sub.add_parser("check-swatches")
    cs.add_argument("image", type=Path)
    cs.add_argument("palette")
    cs.add_argument("--scale", type=float, default=1.0)
    cs.add_argument("--band-top", type=int, default=0)
    cs.add_argument("--band-bottom", type=int, default=None)
    cs.add_argument("--tol", type=int, default=8)

    cr = sub.add_parser("check-region")
    cr.add_argument("image", type=Path)
    cr.add_argument("palette")
    cr.add_argument("--rect", required=True, help="x,y,w,h in client pixels")
    cr.add_argument("--expect", action="append", required=True, choices=ROLES)
    cr.add_argument("--min-pixels", type=int, default=8)
    cr.add_argument("--tol", type=int, default=12)

    ct = sub.add_parser("check-text")
    ct.add_argument("image", type=Path)
    ct.add_argument("palette")
    ct.add_argument("--rect", required=True, help="x,y,w,h in image pixels")
    ct.add_argument("--label", default="text")
    ct.add_argument("--fg", default="WindowText", choices=ROLES)
    ct.add_argument("--bg", default="Window", choices=ROLES)
    ct.add_argument("--inset", type=int, default=0)
    ct.add_argument("--trim-left", type=int, default=0)
    ct.add_argument("--trim-bottom", type=int, default=0)
    ct.add_argument("--tol", type=int, default=24)
    ct.add_argument("--bg-tol", type=int, default=16)
    ct.add_argument("--min-glyph-pixels", type=int, default=8)

    csl = sub.add_parser("check-swatch-labels")
    csl.add_argument("image", type=Path)
    csl.add_argument("palette")
    csl.add_argument("--scale", type=float, default=1.0)
    csl.add_argument("--band-top", type=int, default=0)
    csl.add_argument("--band-bottom", type=int, default=None)
    csl.add_argument("--tol", type=int, default=24)

    cct = sub.add_parser("check-card-text")
    cct.add_argument("image", type=Path)
    cct.add_argument("palette")
    cct.add_argument("--boxes", type=Path, required=True)
    cct.add_argument("--scale", type=float, default=1.0)
    cct.add_argument("--tol", type=int, default=24)
    cct.add_argument('--footer-image',type=Path)
    cct.add_argument('--footer-boxes',type=Path)

    frr = sub.add_parser("find-resting-row")
    frr.add_argument("image", type=Path)
    frr.add_argument("palette")
    frr.add_argument("--top", type=int, required=True)
    frr.add_argument("--bottom", type=int, required=True)
    frr.add_argument("--scale", type=float, default=1.0)
    frr.add_argument("--tol", type=int, default=16)

    crr = sub.add_parser("check-resting-row")
    crr.add_argument("image", type=Path)
    crr.add_argument("palette")
    crr.add_argument("--rect", required=True, help="x,y,w,h in image pixels")
    crr.add_argument("--scale", type=float, default=1.0)
    crr.add_argument("--tol", type=int, default=16)
    crr.add_argument("--text-tol", type=int, default=24)

    acb = sub.add_parser("atspi-card-boxes")
    acb.add_argument("--pid", type=int, required=True)
    acb.add_argument("--wid", required=True)
    acb.add_argument("--timeout", type=float, default=10.0)

    awm = sub.add_parser("atspi-wait-menu")
    awm.add_argument("--pid", type=int, required=True)
    awm.add_argument("--state", choices=["open", "closed"], required=True)
    awm.add_argument("--timeout", type=float, default=8.0)

    lg = sub.add_parser("logs")
    lg.add_argument("tour_case")
    lg.add_argument("home", type=Path)
    lg.add_argument("--os", dest="os_name", choices=["linux", "windows"], default=None)
    lg.add_argument("--extra-palette", action="append", default=[])

    args = parser.parse_args()
    try:
        if args.cmd == "write-settings":
            write_settings(args.home, load_json_arg(args.payload))
        elif args.cmd == "parse-theme-file":
            print(json.dumps(parse_theme_file(args.path), separators=(",", ":")))
        elif args.cmd == "wait-step-end":
            print(wait_step_end(args.home, args.case, args.step, after=args.after, timeout=args.timeout))
        elif args.cmd == "wait-live-step":
            print(wait_live_step(
                args.home,
                after=args.after,
                available=args.available == "true",
                forced_colors=args.forced_colors == "true",
                timeout=args.timeout,
            ))
        elif args.cmd == "check-swatches":
            print(check_swatches(
                args.image,
                args.palette,
                scale=args.scale,
                band_top=args.band_top,
                band_bottom=args.band_bottom,
                tol=args.tol,
            ))
        elif args.cmd == "check-region":
            rect = tuple(int(part) for part in args.rect.split(","))
            if len(rect) != 4:
                raise AssertionError(f"Expected x,y,w,h for --rect, got {args.rect!r}")
            print(check_region_colors(
                args.image,
                args.palette,
                rect,
                args.expect,
                min_pixels=args.min_pixels,
                tol=args.tol,
            ))
        elif args.cmd == "check-text":
            rect = tuple(int(part) for part in args.rect.split(","))
            if len(rect) != 4:
                raise AssertionError(f"Expected x,y,w,h for --rect, got {args.rect!r}")
            print(check_text_box(
                args.image,
                args.palette,
                rect,
                label=args.label,
                expected_fg=args.fg,
                expected_bg=args.bg,
                inset=args.inset,
                trim_left=args.trim_left,
                trim_bottom=args.trim_bottom,
                tol=args.tol,
                bg_tol=args.bg_tol,
                min_glyph_pixels=args.min_glyph_pixels,
            ))
        elif args.cmd == "check-swatch-labels":
            print(check_swatch_labels(
                args.image,
                args.palette,
                scale=args.scale,
                band_top=args.band_top,
                band_bottom=args.band_bottom,
                tol=args.tol,
            ))
        elif args.cmd == "check-card-text":
            print(check_card_text(
                args.image,
                args.palette,
                args.boxes,
                scale=args.scale,
                tol=args.tol,
                footer_image=args.footer_image,
                footer_boxes=args.footer_boxes,
            ))
        elif args.cmd == "find-resting-row":
            print(json.dumps(
                find_resting_row(
                    args.image,
                    args.palette,
                    args.top,
                    args.bottom,
                    scale=args.scale,
                    tol=args.tol,
                ),
                separators=(",", ":"),
            ))
        elif args.cmd == "check-resting-row":
            rect = tuple(int(part) for part in args.rect.split(","))
            if len(rect) != 4:
                raise AssertionError(f"Expected x,y,w,h for --rect, got {args.rect!r}")
            print(check_resting_row(
                args.image,
                args.palette,
                rect,
                scale=args.scale,
                tol=args.tol,
                text_tol=args.text_tol,
            ))
        elif args.cmd == "atspi-card-boxes":
            print(json.dumps(
                atspi_card_boxes(args.pid, args.wid, timeout=args.timeout),
                separators=(",", ":"),
            ))
        elif args.cmd == "atspi-wait-menu":
            print(atspi_wait_menu(args.pid, args.state, timeout=args.timeout))
        elif args.cmd == "logs":
            print(check_logs(
                args.tour_case,
                args.home,
                os_name=args.os_name,
                extra_palette_paths=args.extra_palette,
            ))
    except AssertionError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
