"""Screenshot placement, OCR, trace, and privacy checks for context-menu (#57)."""

import base64
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import iter_lifecycle_lines
import zlib


def decode_json_arg(raw):
    if raw.startswith("base64:"):
        raw = base64.b64decode(raw[7:]).decode("utf-8")
    return json.loads(raw)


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


def longest_dense_run(counts, threshold):
    """Find the longest contiguous span where counts[i] >= threshold."""
    best = None
    start = None
    for i, c in enumerate(counts):
        if c >= threshold:
            if start is None:
                start = i
        else:
            if start is not None:
                if best is None or (i - start) > (best[1] - best[0]):
                    best = (start, i)
                start = None
    if start is not None and (best is None or (len(counts) - start) > (best[1] - best[0])):
        best = (start, len(counts))
    return best


def locate_overlay_box(before_path, after_path, win_rel, diff_thresh=14, min_row_px=100, min_col_px=35):
    """Locate a drawn menu/popover rectangle inside win_rel by pixel diff."""
    wa, ha, ca, ra = read_png(before_path)
    wb, hb, cb, rb = read_png(after_path)
    w, h = min(wa, wb), min(ha, hb)
    x0 = max(0, min(w - 1, int(win_rel["x"])))
    y0 = max(0, min(h - 1, int(win_rel["y"])))
    x1 = max(x0 + 1, min(w, int(win_rel["x"] + win_rel["w"])))
    y1 = max(y0 + 1, min(h, int(win_rel["y"] + win_rel["h"])))

    row_counts = [0] * (y1 - y0)
    changed_rows = []
    for y in range(y0, y1):
        row_a, row_b = ra[y], rb[y]
        xs = []
        for x in range(x0, x1):
            oa, ob = x * ca, x * cb
            if ca >= 3:
                da0, da1, da2 = row_a[oa], row_a[oa + 1], row_a[oa + 2]
            else:
                da0 = da1 = da2 = row_a[oa]
            if cb >= 3:
                db0, db1, db2 = row_b[ob], row_b[ob + 1], row_b[ob + 2]
            else:
                db0 = db1 = db2 = row_b[ob]
            if abs(da0 - db0) > diff_thresh or abs(da1 - db1) > diff_thresh or abs(da2 - db2) > diff_thresh:
                xs.append(x - x0)
        row_counts[y - y0] = len(xs)
        changed_rows.append(xs)

    y_span = longest_dense_run(row_counts, min_row_px)
    if y_span is None:
        max_row = max(row_counts) if row_counts else 0
        raise SystemExit(
            f"Could not locate drawn overlay in {Path(after_path).name} vs {Path(before_path).name} "
            f"(max changed px/row={max_row}, threshold={min_row_px})."
        )
    ry0, ry1 = y_span
    col_counts = [0] * (x1 - x0)
    for ry in range(ry0, ry1):
        for rx in changed_rows[ry]:
            col_counts[rx] += 1
    x_span = longest_dense_run(col_counts, min(min_col_px, max(10, (ry1 - ry0) // 2)))
    if x_span is None:
        max_col = max(col_counts) if col_counts else 0
        raise SystemExit(
            f"Could not locate overlay columns in {Path(after_path).name} "
            f"(rows {ry0}..{ry1}, max changed px/col={max_col})."
        )
    rx0, rx1 = x_span
    return {
        "x": x0 + rx0,
        "y": y0 + ry0,
        "w": rx1 - rx0,
        "h": ry1 - ry0,
    }


def check_placement(args):
    """Verify overlay placement directly from before/after screenshots + optional a11y bounds."""
    # Usage: placement <before_png> <after_png> <spec_json_or_base64>
    before_path, after_path = Path(args[0]), Path(args[1])
    spec = decode_json_arg(args[2])
    ox = int(spec["origin"]["x"])
    oy = int(spec["origin"]["y"])
    win = spec["window"]
    win_rel = {"x": win["x"] - ox, "y": win["y"] - oy, "w": win["w"], "h": win["h"]}
    min_row = int(spec.get("min_row_px", 100))
    min_col = int(spec.get("min_col_px", 35))
    diff_thresh = int(spec.get("diff_thresh", 14))

    rel_box = locate_overlay_box(before_path, after_path, win_rel, diff_thresh, min_row, min_col)
    drawn = {
        "x": rel_box["x"] + ox,
        "y": rel_box["y"] + oy,
        "w": rel_box["w"],
        "h": rel_box["h"],
    }
    dl, dt = drawn["x"], drawn["y"]
    dr, db = dl + drawn["w"], dt + drawn["h"]
    wl, wt = int(win["x"]), int(win["y"])
    wr, wb = wl + int(win["w"]), wt + int(win["h"])

    mode = spec["mode"]
    errors = []

    min_w = int(spec.get("min_width", 180))
    min_h = int(spec.get("min_height", 50))
    if drawn["w"] < min_w:
        errors.append(f"drawn width {drawn['w']} < {min_w}")
    if drawn["h"] < min_h:
        errors.append(f"drawn height {drawn['h']} < {min_h}")

    # Window edge clearance (contract: 8px margin; allow 4px for drop shadow halo).
    edge_tol = int(spec.get("edge_margin_min", 2))
    if dl < wl + edge_tol:
        errors.append(f"drawn left {dl} too close to window left {wl}")
    if dr > wr - edge_tol:
        errors.append(f"drawn right {dr} too close to window right {wr}")
    if dt < wt + edge_tol:
        errors.append(f"drawn top {dt} too close to window top {wt}")
    if db > wb - edge_tol:
        errors.append(f"drawn bottom {db} too close to window bottom {wb}")

    if mode == "pointer-right-below":
        px, py = int(spec["pointer"]["x"]), int(spec["pointer"]["y"])
        # Menu must open to the right and below pointer, never covering it.
        if dl < px - 4 or dl > px + 28:
            errors.append(f"expected drawn left near pointer x={px} (+2), got {dl}")
        if dt < py - 4 or dt > py + 28:
            errors.append(f"expected drawn top near pointer y={py} (+2), got {dt}")
    elif mode == "pointer-flip-left":
        px, py = int(spec["pointer"]["x"]), int(spec["pointer"]["y"])
        # Near right edge: menu must flip to the LEFT of pointer, never under it.
        if dr > px + 4:
            errors.append(f"expected flipped menu right <= pointer x={px}, got {dr}")
        if px - dr > 36:
            errors.append(f"flipped menu right {dr} too far from pointer x={px}")
    elif mode == "pointer-flip-above":
        px, py = int(spec["pointer"]["x"]), int(spec["pointer"]["y"])
        # Near bottom edge: menu must flip ABOVE pointer, never under it.
        if db > py + 4:
            errors.append(f"expected flipped menu bottom <= pointer y={py}, got {db}")
        if py - db > 36:
            errors.append(f"flipped menu bottom {db} too far from pointer y={py}")
    elif mode == "below-trigger":
        trig = spec["trigger"]
        tl, tt = int(trig["x"]), int(trig["y"])
        tb = tt + int(trig["h"])
        if dt < tb - 6 or dt > tb + 28:
            errors.append(f"expected menu top near trigger bottom {tb}, got {dt}")
        if abs(dl - tl) > 24:
            errors.append(f"expected menu left near trigger left {tl}, got {dl}")
    elif mode == "keyboard-target":
        trig = spec["trigger"]
        tl, tt = int(trig["x"]), int(trig["y"])
        tb = tt + int(trig["h"])
        if abs(dl - tl) > 32:
            errors.append(f"expected keyboard menu left near target left {tl}, got {dl}")
        if dt < tb - 6 or dt > tb + 32:
            errors.append(f"expected keyboard menu top near target bottom {tb}, got {dt}")
        if "parked_pointer" in spec:
            px, py = int(spec["parked_pointer"]["x"]), int(spec["parked_pointer"]["y"])
            if abs(dl - px) < 40:
                errors.append(f"keyboard menu opened at parked pointer x={px} (drawn left={dl})")
    elif mode == "caret-right":
        field = spec["field"]
        fl = int(field["x"])
        min_offset = int(spec.get("min_offset_x", 80))
        if dl < fl + min_offset:
            errors.append(
                f"expected caret-anchored menu left >= field.x+{min_offset} ({fl + min_offset}), got {dl}"
            )
    elif mode == "caret-multiline":
        field = spec["field"]
        fl, ft = int(field["x"]), int(field["y"])
        # Caret is down in a scrolled multi-line area (near bottom line, right of left edge).
        if dl <= fl + 12 and dt <= ft + 20:
            errors.append(
                f"expected scrolled multi-line caret menu away from field top-left ({fl},{ft}), got ({dl},{dt})"
            )
    elif mode == "popover":
        trig = spec["trigger"]
        tb = int(trig["y"]) + int(trig["h"])
        if dt < tb - 8:
            errors.append(f"expected popover below trigger bottom {tb}, got {dt}")
    else:
        raise SystemExit(f"Unknown placement mode {mode!r}")

    if "a11y_menu" in spec and spec["a11y_menu"]:
        am = spec["a11y_menu"]
        # Verify a11y menu bounds align closely with drawn pixels (allowing shadow halo).
        if abs(int(am["x"]) - dl) > 20 or abs(int(am["y"]) - dt) > 20:
            errors.append(f"a11y menu {am} diverges from screenshot overlay {drawn}")
        if mode in ("pointer-right-below", "pointer-flip-left", "pointer-flip-above"):
            px, py = int(spec["pointer"]["x"]), int(spec["pointer"]["y"])
            al, at = int(am["x"]), int(am["y"])
            ar, ab = al + int(am["w"]), at + int(am["h"])
            if al <= px < ar and at <= py < ab:
                errors.append(f"a11y menu {am} covers pointer ({px},{py})")
            if al < wl + 6 or ar > wr - 6 or at < wt + 6 or ab > wb - 6:
                errors.append(f"a11y menu {am} violates window edge margin (window {win})")

    if errors:
        raise SystemExit(
            f"Placement check [{mode}] failed on {after_path.name}: "
            + "; ".join(errors)
            + f" (drawn={drawn}, win={win})"
        )
    print(f"Placement [{mode}] verified from {after_path.name}: drawn={drawn}, win={win}")


def check_ocr(args):
    # Usage: ocr <tesseract> <png> [--psm N] [--absent <pattern>]... [--present <pattern>]...
    engine = args[0]
    image = Path(args[1])
    psm = "6"
    present = []
    absent = []
    i = 2
    while i < len(args):
        if args[i] == "--psm":
            psm = args[i + 1]
            i += 2
        elif args[i] == "--absent":
            absent.append(args[i + 1])
            i += 2
        elif args[i] == "--present":
            present.append(args[i + 1])
            i += 2
        else:
            present.append(args[i])
            i += 1
    output = subprocess.check_output(
        [engine, str(image), "stdout", "--psm", psm],
        encoding="utf-8",
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    image.with_suffix(".txt").write_text(output, encoding="utf-8")
    normalized = " ".join(output.split())
    missing = [pat for pat in present if not re.search(pat, normalized, re.IGNORECASE)]
    unwanted = [pat for pat in absent if re.search(pat, normalized, re.IGNORECASE)]
    if missing or unwanted:
        raise SystemExit(
            f"{image.name} OCR mismatch: missing={missing}, unwanted={unwanted}; observed={normalized!r}"
        )
    print(f"{image.name} OCR matched present={present} absent={absent}: {normalized[:160]!r}")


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
        if any(g.get("name") == "context-menu-tour-init" for g in groups):
            raise SystemExit("CONTEXT_MENU_TOUR unset still logged context-menu-tour-init.")
        print("Verified context-menu-tour-init did not run without CONTEXT_MENU_TOUR.")
        return

    if mode == "closed-menu":
        reason = args[2]
        minimum = int(args[3]) if len(args) > 3 else 1
        hits = [
            e for e in events
            if e.get("level") == "DEBUG"
            and e.get("message") == "closed menu"
            and e.get("fields", {}).get("reason") == reason
        ]
        if len(hits) < minimum:
            observed = [
                (e.get("level"), e.get("message"), e.get("fields"))
                for e in events
                if "closed" in (e.get("message") or "")
            ]
            raise SystemExit(
                f"Expected >= {minimum} DEBUG 'closed menu' with reason={reason!r}, found {len(hits)}; "
                f"observed={observed[-12:]}"
            )
        print(f"Verified closed menu reason={reason!r} count={len(hits)} (>= {minimum}).")
        return

    if mode == "closed-popover":
        reason = args[2]
        minimum = int(args[3]) if len(args) > 3 else 1
        hits = [
            e for e in events
            if e.get("level") == "DEBUG"
            and e.get("message") == "closed popover"
            and e.get("fields", {}).get("reason") == reason
        ]
        if len(hits) < minimum:
            observed = [
                (e.get("level"), e.get("message"), e.get("fields"))
                for e in events
                if "closed" in (e.get("message") or "")
            ]
            raise SystemExit(
                f"Expected >= {minimum} DEBUG 'closed popover' with reason={reason!r}, found {len(hits)}; "
                f"observed={observed[-12:]}"
            )
        print(f"Verified closed popover reason={reason!r} count={len(hits)} (>= {minimum}).")
        return

    if mode == "menu-run-no-labels":
        forbidden = args[2:]
        runs = [g for g in groups if g.get("name") == "menu-run"]
        if not runs:
            raise SystemExit("Expected at least one menu-run group in lifecycle.jsonl.")
        bad = []
        for g in runs:
            fields = g.get("fields", {})
            item = fields.get("item")
            if not isinstance(item, int):
                bad.append(f"non-integer item in {fields}")
            raw_fields = json.dumps(fields)
            for label in forbidden:
                if label in raw_fields:
                    bad.append(f"label {label!r} appeared in menu-run {fields}")
        if bad:
            raise SystemExit("menu-run check failed: " + "; ".join(bad))
        print(f"Verified {len(runs)} menu-run span(s) log integer item indices and no item labels.")
        return

    if mode == "no-leaks":
        secrets = args[2:]
        logs_dir = Path(home) / "logs"
        leaks = []
        for filename in ("yard.log.old", "yard.log", "lifecycle.old.jsonl", "lifecycle.jsonl"):
            path = logs_dir / filename
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for secret in secrets:
                if secret in text:
                    leaks.append(f"{filename} leaked {secret!r}")
        if leaks:
            raise SystemExit("Privacy check failed: " + "; ".join(leaks))
        print(f"Verified none of {len(secrets)} typed text sentinel(s) appeared in yard.log or lifecycle.jsonl.")
        return

    if mode == "menu-run-count":
        expected = int(args[2])
        actual = sum(1 for g in groups if g.get("name") == "menu-run")
        if actual != expected:
            raise SystemExit(f"Expected exactly {expected} menu-run spans, found {actual}.")
        print(f"Verified menu-run span count == {actual}.")
        return

    raise SystemExit(f"Unknown trace check mode {mode!r}")


def main():
    cmd = sys.argv[1]
    if cmd == "placement":
        check_placement(sys.argv[2:])
    elif cmd == "ocr":
        check_ocr(sys.argv[2:])
    elif cmd == "trace":
        check_trace(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
