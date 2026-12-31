"""Screenshot underline/geometry, OCR, trace, and privacy checks for app-menu-bar (#58)."""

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
from logs import iter_lifecycle_lines, lifecycle_paths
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


def px_diff(row_a, row_b, x, ca, cb):
    oa, ob = x * ca, x * cb
    if ca >= 3:
        a0, a1, a2 = row_a[oa], row_a[oa + 1], row_a[oa + 2]
    else:
        a0 = a1 = a2 = row_a[oa]
    if cb >= 3:
        b0, b1, b2 = row_b[ob], row_b[ob + 1], row_b[ob + 2]
    else:
        b0 = b1 = b2 = row_b[ob]
    return max(abs(a0 - b0), abs(a1 - b1), abs(a2 - b2))


def longest_run_in_row(row_a, row_b, x0, x1, ca, cb, thresh):
    best = 0
    best_start = -1
    cur = 0
    cur_start = -1
    total = 0
    for x in range(x0, x1):
        if px_diff(row_a, row_b, x, ca, cb) >= thresh:
            total += 1
            if cur == 0:
                cur_start = x
            cur += 1
            if cur > best:
                best = cur
                best_start = cur_start
        else:
            cur = 0
    return best, best_start, total


def check_underlines(args):
    # Usage: underlines <before_png> <after_png> <spec_json_or_base64>
    before_path, after_path = Path(args[0]), Path(args[1])
    spec = decode_json_arg(args[2])
    wa, ha, ca, ra = read_png(before_path)
    wb, hb, cb, rb = read_png(after_path)
    w, h = min(wa, wb), min(ha, hb)
    ox = int(spec.get("origin", {}).get("x", 0))
    oy = int(spec.get("origin", {}).get("y", 0))
    diff_thresh = int(spec.get("diff_thresh", 20))
    expect_present = bool(spec.get("expect_present", True))
    scale = float(spec.get("scale", 1.0))
    min_run = max(3, int(round(3 * scale)))

    errors = []
    evidence = []
    for btn in spec["buttons"]:
        name = btn["name"]
        bx = max(0, min(w - 1, int(btn["x"]) - ox))
        by = max(0, min(h - 1, int(btn["y"]) - oy))
        bw = max(1, min(w - bx, int(btn["w"])))
        bh = max(1, min(h - by, int(btn["h"])))
        x0 = min(w - 1, bx + 2)
        x1 = max(x0 + 1, min(w, bx + bw - 2))
        top_y0 = min(h - 1, by + 2)
        top_y1 = max(top_y0 + 1, min(h, by + int(bh * 0.48)))
        bot_y0 = min(h - 1, by + int(bh * 0.50))
        bot_y1 = max(bot_y0 + 1, min(h, by + bh))

        top_best = 0
        for y in range(top_y0, top_y1):
            run, _, _ = longest_run_in_row(ra[y], rb[y], x0, x1, ca, cb, diff_thresh)
            if run > top_best:
                top_best = run

        bot_best = 0
        bot_best_y = -1
        bot_best_x = -1
        for y in range(bot_y0, bot_y1):
            run, start, _ = longest_run_in_row(ra[y], rb[y], x0, x1, ca, cb, diff_thresh)
            if run > bot_best:
                bot_best = run
                bot_best_y = y
                bot_best_x = start

        max_allowed_run = max(int(round(18 * scale)), int(bw * 0.72))
        evidence.append(
            f"{name}(bot_run={bot_best}@y={bot_best_y},x={bot_best_x},top_run={top_best},w={bw})"
        )
        if expect_present:
            if bot_best < min_run:
                errors.append(
                    f"{name}: expected access-key underline run >= {min_run}px in lower half, got {bot_best}px"
                )
            elif bot_best > max_allowed_run:
                errors.append(
                    f"{name}: changed run {bot_best}px > {max_allowed_run}px (looks like full background change, not single-letter underline)"
                )
            if top_best >= max(int(bw * 0.65), int(round(16 * scale))):
                errors.append(
                    f"{name}: upper half also changed widely (top_run={top_best}px); expected resting button with underline only"
                )
        else:
            if bot_best >= min_run:
                errors.append(
                    f"{name}: expected no underline diff (< {min_run}px), found {bot_best}px at y={bot_best_y}"
                )

    if errors:
        raise SystemExit(
            f"Underline check (expect_present={expect_present}) failed on {after_path.name} vs {before_path.name}: "
            + "; ".join(errors)
            + " | "
            + ", ".join(evidence)
        )
    print(
        f"Underline check (expect_present={expect_present}) passed on {after_path.name} vs {before_path.name}: "
        + ", ".join(evidence)
    )


def check_bar_geometry(args):
    # Usage: bar-geometry <spec_json_or_base64>
    spec = decode_json_arg(args[0])
    win = spec["window"]
    items = spec["items"]
    expected = spec["expected_names"]
    scale = float(spec.get("scale", 1.0))
    left_captions = spec.get("left_captions", [])
    right_captions = spec.get("right_captions", [])
    errors = []

    actual_names = [it["name"] for it in items]
    if actual_names != expected:
        errors.append(f"menu order/names mismatch: expected {expected}, got {actual_names}")
    for name in actual_names:
        if "&" in name:
            errors.append(f"menu name {name!r} retained '&' access-key marker")

    if items:
        first = items[0]["bounds"]
        last = items[-1]["bounds"]
        if not first or not last:
            errors.append(f"missing bounds on menu bar items: {items}")
        else:
            # Top of window (title bar band).
            max_top = win["y"] + int(round(56 * scale))
            if first["y"] < win["y"] - 4 or first["y"] > max_top:
                errors.append(f"first menu y={first['y']} outside title bar band [{win['y']}..{max_top}]")
            # Left-aligned start of title bar (after any left caption buttons).
            if left_captions:
                max_lc_right = max(c["x"] + c["w"] for c in left_captions)
                if first["x"] < max_lc_right - 2:
                    errors.append(f"first menu x={first['x']} overlaps left caption right={max_lc_right}")
                if first["x"] > max_lc_right + int(round(80 * scale)):
                    errors.append(f"first menu x={first['x']} too far from left caption right={max_lc_right}")
            else:
                if first["x"] < win["x"] - 4 or first["x"] > win["x"] + int(round(140 * scale)):
                    errors.append(f"first menu x={first['x']} not at start of left group (win.x={win['x']})")

            # Strictly increasing x in order and aligned on one row.
            for i in range(len(items) - 1):
                a, b = items[i]["bounds"], items[i + 1]["bounds"]
                if a["x"] + a["w"] > b["x"] + 2:
                    errors.append(
                        f"items {items[i]['name']!r} ({a}) and {items[i+1]['name']!r} ({b}) overlap or out of order"
                    )
                if abs(a["y"] - b["y"]) > int(round(6 * scale)):
                    errors.append(
                        f"items {items[i]['name']!r} y={a['y']} and {items[i+1]['name']!r} y={b['y']} misaligned"
                    )

            last_right = last["x"] + last["w"]
            if last_right > win["x"] + win["w"] + 2:
                errors.append(f"last menu right={last_right} exceeds window right={win['x'] + win['w']}")
            if right_captions:
                min_rc_x = min(c["x"] for c in right_captions)
                if last_right > min_rc_x + 2:
                    errors.append(f"last menu right={last_right} overlaps right caption x={min_rc_x}")

    if errors:
        raise SystemExit("Bar geometry check failed: " + "; ".join(errors))
    print(
        f"Bar geometry verified: names={actual_names}, "
        f"span=[{items[0]['bounds']['x']}..{items[-1]['bounds']['x'] + items[-1]['bounds']['w']}], "
        f"win={win}, left_captions={len(left_captions)}, right_captions={len(right_captions)}"
    )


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
        if any(g.get("name") == "app-menu-bar-tour-init" for g in groups):
            raise SystemExit("APP_MENU_BAR_TOUR unset still logged app-menu-bar-tour-init.")
        builds = [
            g for g in groups
            if g.get("name") == "menu-bar-build"
            and g.get("fields", {}).get("menus") == 5
            and g.get("fields", {}).get("collapsed") is False
        ]
        if not builds:
            observed = [g for g in groups if g.get("name") == "menu-bar-build"]
            raise SystemExit(
                f"Expected production menu-bar-build{{menus=5, collapsed=false}}, observed={observed}"
            )
        print(f"Verified inactive tour (no app-menu-bar-tour-init) and production menu-bar-build(menus=5, collapsed=false) count={len(builds)}.")
        return

    if mode == "count-group":
        name = args[2]
        print(sum(1 for g in groups if g.get("name") == name))
        return

    if mode == "count-group-field":
        name, key, val = args[2], args[3], args[4]
        print(
            sum(
                1
                for g in groups
                if g.get("name") == name and str(g.get("fields", {}).get(key)) == val
            )
        )
        return

    if mode == "assert-group-count":
        name = args[2]
        expected = int(args[3])
        actual = sum(1 for g in groups if g.get("name") == name)
        if actual != expected:
            observed = [g for g in groups if g.get("name") == name]
            raise SystemExit(f"Expected {name} count == {expected}, found {actual}; observed={observed[-8:]}")
        print(f"Verified {name} group count == {actual}.")
        return

    if mode == "left-bar":
        reason = args[2]
        minimum = int(args[3]) if len(args) > 3 else 1
        hits = [
            e for e in events
            if e.get("level") == "DEBUG"
            and e.get("message") == "left application menu bar"
            and e.get("fields", {}).get("reason") == reason
        ]
        if len(hits) < minimum:
            observed = [
                (e.get("level"), e.get("message"), e.get("fields"))
                for e in events
                if "application menu" in (e.get("message") or "") or "closed" in (e.get("message") or "")
            ]
            raise SystemExit(
                f"Expected >= {minimum} DEBUG 'left application menu bar' reason={reason!r}, found {len(hits)}; "
                f"observed={observed[-12:]}"
            )
        print(f"Verified left application menu bar reason={reason!r} count={len(hits)} (>= {minimum}).")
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
                f"Expected >= {minimum} DEBUG 'closed menu' reason={reason!r}, found {len(hits)}; "
                f"observed={observed[-12:]}"
            )
        print(f"Verified closed menu reason={reason!r} count={len(hits)} (>= {minimum}).")
        return

    if mode == "no-labels":
        forbidden = args[2:]
        logs_dir = Path(home) / "logs"
        leaks = []
        for filename in ("yard.log.old", "yard.log", "lifecycle.old.jsonl", "lifecycle.jsonl"):
            path = logs_dir / filename
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if filename in ("lifecycle.old.jsonl", "lifecycle.jsonl"):
                kept = []
                for line in text.splitlines():
                    row = json.loads(line)
                    if (row.get("target") == "yard_shell::system_events"
                            and row.get("message") in ("read system field", "reading changed")
                            and row.get("fields", {}).get("value") == "Unavailable"):
                        row["fields"]["value"] = "<system status>"
                        line = json.dumps(row)
                    kept.append(line)
                text = "\n".join(kept)
            for label in forbidden:
                if label in text:
                    leaks.append(f"{filename} contained {label!r}")
        if leaks:
            raise SystemExit("No-label log check failed: " + "; ".join(leaks))
        print(f"Verified none of {len(forbidden)} menu/item label(s) appeared in yard.log or lifecycle.jsonl.")
        return

    if mode == "menu-open-ids":
        # Verify every menu-open span from app menu bar uses app-menu-<index> or yard-menu-bar-overflow (never a label).
        opens = [g for g in groups if g.get("name") == "menu-open"]
        if not opens:
            raise SystemExit("Expected at least one menu-open span.")
        bad = []
        for g in opens:
            mid = str(g.get("fields", {}).get("id", ""))
            if not re.fullmatch(r"(?:app-menu-\d+|yard-menu-bar-overflow|text-context-menu)", mid):
                bad.append(f"unexpected menu-open id={mid!r} in {g}")
        if bad:
            raise SystemExit("menu-open id check failed: " + "; ".join(bad))
        print(f"Verified {len(opens)} menu-open span(s) use safe menu IDs.")
        return

    raise SystemExit(f"Unknown trace check mode {mode!r}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    cmd = sys.argv[1]
    if cmd == "underlines":
        check_underlines(sys.argv[2:])
    elif cmd == "bar-geometry":
        check_bar_geometry(sys.argv[2:])
    elif cmd == "ocr":
        check_ocr(sys.argv[2:])
    elif cmd == "trace":
        check_trace(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
