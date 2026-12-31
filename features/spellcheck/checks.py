"""Verify real Linux spellcheck traces, privacy, underlines, and context menu items."""

import argparse
import json
import os
from pathlib import Path
import re
import struct
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

LOADING_ITEM = "Loading spelling suggestions\u2026"
NO_SUGGESTIONS_ITEM = "No suggestions"
IGNORE_ITEM = "Ignore"
LEARN_ITEM = "Learn in this app"
STANDARD_TEXT_ITEMS = ("Undo", "Redo", "Cut", "Copy", "Paste", "Select All")

FORBIDDEN_FIELDS = {
    "text",
    "word",
    "suggestion",
    "suggestions",
    "url",
    "path",
    "paths",
    "file_name",
    "filename",
    "dic",
    "aff",
    "dir",
    "folder",
    "title",
    "data",
}

EXTRA_PRIVATE_MARKERS = (
    "Tôi thich đọc sách",
    "Tôi đang đoc sách trong thư viẹn",
    "thư viẹn",
    "viẹn",
    ".local/share/hunspell",
)

DICT_FILE_PATTERN = re.compile(r"(?i)\b(?:en_us|vi_vn)\.(?:aff|dic)\b")


def read_png_rgb(path):
    """Read an 8-bit or indexed non-interlaced PNG into (width, height, rgb_rows)."""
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
            elif bit_depth != 8:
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
        rgb = bytearray(width * 3)
        if color_type == 3:
            mask = (1 << bit_depth) - 1
            ppb = 8 // bit_depth
            for x in range(width):
                ci = (row[x // ppb] >> (8 - bit_depth * (1 + (x % ppb)))) & mask
                rgb[x * 3:x * 3 + 3] = plte[ci]
        elif color_type == 2:
            rgb[:] = row[:width * 3]
        elif color_type == 6:
            for x in range(width):
                rgb[x * 3:x * 3 + 3] = row[x * 4:x * 4 + 3]
        elif color_type == 0:
            for x in range(width):
                v = row[x]
                rgb[x * 3:x * 3 + 3] = bytes((v, v, v))
        elif color_type == 4:
            for x in range(width):
                v = row[x * 2]
                rgb[x * 3:x * 3 + 3] = bytes((v, v, v))
        rows.append(bytes(rgb))
    return width, height, rows


def is_warning_pixel(r, g, b):
    """Match One Light (#a48819) and One Dark (#dec184) warning colour, including antialiasing."""
    return (r - b) >= 18 and (g - b) >= 12 and r >= g


def check_underline(on_path, off_path, *, label="field", password_on=None, password_off=None):
    w1, h1, rows_on = read_png_rgb(on_path)
    w2, h2, rows_off = read_png_rgb(off_path)
    assert (w1, h1) == (w2, h2), f"{label}: crop dimensions changed ({w1}x{h1} vs {w2}x{h2})"
    changed = []
    for y in range(h1):
        row_on = rows_on[y]
        row_off = rows_off[y]
        for x in range(w1):
            base = x * 3
            r1, g1, b1 = row_on[base], row_on[base + 1], row_on[base + 2]
            r2, g2, b2 = row_off[base], row_off[base + 1], row_off[base + 2]
            if (
                is_warning_pixel(r1, g1, b1)
                and not is_warning_pixel(r2, g2, b2)
                and max(abs(r1 - r2), abs(g1 - g2), abs(b1 - b2)) >= 12
            ):
                changed.append((x, y))
    xs = {x for x, _ in changed}
    assert len(changed) >= 15 and len(xs) >= 15, (
        f"{label}: expected warning-coloured underline pixels to appear with spelling on and "
        f"disappear when off; found {len(changed)} pixels across {len(xs)} columns"
    )
    lower_cutoff = int(h1 * 0.45)
    lower = [pt for pt in changed if pt[1] >= lower_cutoff]
    assert len(lower) * 5 >= len(changed) * 4, (
        f"{label}: warning pixels not concentrated in lower text band (y>={lower_cutoff}): "
        f"{len(lower)}/{len(changed)}"
    )
    summary = (
        f"{label}: verified warning underline ({len(changed)} pixels, "
        f"x={min(xs)}..{max(xs)}, y={min(y for _, y in changed)}..{max(y for _, y in changed)})"
    )
    if password_on is not None and password_off is not None:
        pw1, ph1, p_on = read_png_rgb(password_on)
        pw2, ph2, p_off = read_png_rgb(password_off)
        assert (pw1, ph1) == (pw2, ph2), f"Password: crop dimensions changed ({pw1}x{ph1} vs {pw2}x{ph2})"
        pw_warning = 0
        pw_changed = 0
        for y in range(ph1):
            ron = p_on[y]
            roff = p_off[y]
            for x in range(pw1):
                base = x * 3
                r1, g1, b1 = ron[base], ron[base + 1], ron[base + 2]
                r2, g2, b2 = roff[base], roff[base + 1], roff[base + 2]
                if is_warning_pixel(r1, g1, b1):
                    pw_warning += 1
                    if not is_warning_pixel(r2, g2, b2) and max(abs(r1 - r2), abs(g1 - g2), abs(b1 - b2)) >= 12:
                        pw_changed += 1
        assert pw_changed == 0 and pw_warning < 5, (
            f"Password: unexpected warning-coloured pixels (warning={pw_warning}, changed={pw_changed})"
        )
        summary += "; Password has no underline"
    return summary


def check_menu(menu_data):
    """Verify the spelling context menu starts with 1..5 suggestions, Ignore, Learn, then text items."""
    raw_items = menu_data.get("items", [])
    entries = [
        item
        for item in raw_items
        if item.get("role") in ("menu item", "check menu item")
        or (item.get("name") and item.get("role") not in ("split pane", "separator"))
    ]
    names = [item["name"] for item in entries]
    assert IGNORE_ITEM in names, f"Missing {IGNORE_ITEM!r} in menu items: {names}"
    assert LEARN_ITEM in names, f"Missing {LEARN_ITEM!r} in menu items: {names}"
    idx_ignore = names.index(IGNORE_ITEM)
    idx_learn = names.index(LEARN_ITEM)
    assert idx_learn == idx_ignore + 1, (
        f"Expected {LEARN_ITEM!r} immediately after {IGNORE_ITEM!r}; items={names}"
    )
    suggestions = entries[:idx_ignore]
    assert 1 <= len(suggestions) <= 5, (
        f"Expected 1..5 suggestions before {IGNORE_ITEM!r}; found {len(suggestions)} in {names}"
    )
    for item in suggestions:
        assert item["name"] not in (LOADING_ITEM, NO_SUGGESTIONS_ITEM), (
            f"Placeholder item {item['name']!r} appeared instead of real suggestion"
        )
        assert item.get("enabled", True) and item.get("n_actions", 0) >= 1, (
            f"Suggestion item is not clickable: {item}"
        )
    for idx in (idx_ignore, idx_learn):
        item = entries[idx]
        assert item.get("enabled", True) and item.get("n_actions", 0) >= 1, (
            f"Spelling action {item['name']!r} is not clickable: {item}"
        )
    tail = names[idx_learn + 1:]
    for standard in STANDARD_TEXT_ITEMS:
        assert standard in tail, f"Missing standard text menu item {standard!r} after {LEARN_ITEM!r}: {names}"
    return [item["name"] for item in suggestions]


def _whole_word_present(word, text):
    return re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text) is not None


def check_logs(case, home, manifest_path, *, extra_markers=(), menu_json=None):
    from logs import lifecycle_paths, read_lifecycle_text
    from results import diagnostic_check

    home = Path(home)
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    logs = home / "logs"
    assert (logs / "yard.log").is_file(), "Missing yard.log"
    assert lifecycle_paths(logs), "Missing lifecycle.jsonl"

    detail, failed, _, restarts, _ = diagnostic_check(
        case, "linux", None, (), True, home=home
    )
    assert not failed and not restarts, detail

    trace_text = read_lifecycle_text(logs)
    records = [json.loads(line) for line in trace_text.splitlines() if line.strip()]
    groups = {row["id"]: row for row in records if row["kind"] == "group-start"}

    def named(group_name):
        return [g for g in groups.values() if g["name"] == group_name]

    def events(group):
        return [r for r in records if r["kind"] == "line" and r.get("group") == group["id"]]

    assert named(manifest["init"]), f"Missing init group {manifest['init']}"

    # 1. No WARN or ERROR in any spellcheck group or spellcheck target.
    for row in records:
        group = row if row["kind"] == "group-start" else groups.get(row.get("group"))
        in_spellcheck_group = bool(group and group["name"].startswith("spellcheck-"))
        target = row.get("target") or ""
        in_spellcheck_target = target.startswith(("yard_ui::spellcheck", "spellcheck_tour"))
        if in_spellcheck_group or in_spellcheck_target:
            assert row.get("level") not in ("WARN", "ERROR"), (
                f"Unexpected {row.get('level')} in spellcheck trace: {row}"
            )
        if in_spellcheck_group:
            bad_fields = FORBIDDEN_FIELDS.intersection(row.get("fields", {}))
            assert not bad_fields, f"Forbidden private field(s) {sorted(bad_fields)} in {group['name']}"

    diagnostic_paths = sorted(logs.glob("yard.log*"))
    for path in diagnostic_paths:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            match = re.match(r"^\S+\s+(WARN|ERROR)\s+\[([^]]+)\]\s+(.*)$", line)
            if not match:
                continue
            level, target, message = match.groups()
            lowered = message.casefold()
            if (
                target.startswith(("yard_ui::spellcheck", "spellcheck_tour"))
                or "spellcheck" in lowered
                or "hunspell" in lowered
            ):
                raise AssertionError(f"Unexpected spellcheck {level} in {path.name}: {line}")

    # 2. Privacy scan across every application log stream.
    markers = list(manifest.get("private_markers", []))
    markers.extend(EXTRA_PRIVATE_MARKERS)
    home_hunspell = os.path.expanduser("~/.local/share/hunspell")
    if home_hunspell and home_hunspell.startswith("/"):
        markers.append(home_hunspell)
    markers.extend(m for m in extra_markers if m)

    streams = [("lifecycle.jsonl", trace_text)]
    for path in diagnostic_paths:
        streams.append((path.name, path.read_text(encoding="utf-8", errors="replace")))
    for extra_name in ("stdout.log", "stderr.log"):
        extra_path = home.parent / extra_name
        if extra_path.is_file():
            streams.append((extra_name, extra_path.read_text(encoding="utf-8", errors="replace")))

    for stream_name, content in streams:
        for marker in markers:
            assert marker not in content, f"Private marker leaked in {stream_name}"
        assert DICT_FILE_PATTERN.search(content) is None, f"Dictionary filename leaked in {stream_name}"

    # 3. Case-specific trace checks.
    discovers = named("spellcheck-discover")
    loads = named("spellcheck-load")
    checks = named("spellcheck-check")
    suggests = named("spellcheck-suggest")

    for group_list, label in (
        (discovers, "spellcheck-discover"),
        (loads, "spellcheck-load"),
        (checks, "spellcheck-check"),
        (suggests, "spellcheck-suggest"),
    ):
        for group in group_list:
            assert group["fields"].get("backend") == "linux", (
                f"{label} expected backend=linux, got {group['fields']}"
            )

    if case == "spellcheck-fields-linux":
        assert discovers, "Missing spellcheck-discover{backend=linux}"
        assert any(
            ev.get("level") == "DEBUG"
            and ev.get("message") == "spellcheck discovery finished"
            and type(ev.get("fields", {}).get("count")) is int
            and ev["fields"]["count"] >= 2
            for g in discovers
            for ev in events(g)
        ), "Missing spellcheck-discover finished event with count >= 2"
        assert len(loads) == 2, (
            f"Expected exactly 2 spellcheck-load{{backend=linux}} groups (en and vi once each), found {len(loads)}"
        )
        for group in loads:
            assert any(
                ev.get("level") == "DEBUG"
                and ev.get("message") == "spellcheck dictionary load finished"
                and ev.get("fields", {}).get("result") == "available"
                and type(ev.get("fields", {}).get("elapsed_us")) is int
                and ev["fields"]["elapsed_us"] >= 0
                for ev in events(group)
            ), f"Missing available load result and elapsed_us in {group}"
        assert len(checks) >= 3, (
            f"Expected at least 3 spellcheck-check{{backend=linux}} groups, found {len(checks)}"
        )
        for group in checks:
            assert any(
                ev.get("level") == "DEBUG"
                and ev.get("message") == "spellcheck check finished"
                and type(ev.get("fields", {}).get("count")) is int
                and ev["fields"]["count"] >= 1
                for ev in events(group)
            ), f"Missing spellcheck-check count >= 1 in {group}"
        assert not any(
            ev.get("message") == "spellcheck unavailable"
            for g in discovers
            for ev in events(g)
        ), "Unexpected spellcheck unavailable event when dictionaries are installed"
    elif case == "spellcheck-fields-no-dictionaries-linux":
        assert len(discovers) >= 3, (
            f"Expected at least 3 spellcheck-discover{{backend=linux}} groups, found {len(discovers)}"
        )
        for group in discovers:
            group_events = events(group)
            assert any(
                ev.get("level") == "DEBUG"
                and ev.get("message") == "spellcheck discovery finished"
                and ev.get("fields", {}).get("count") == 0
                for ev in group_events
            ), f"Expected discovery count=0 without dictionaries in {group}"
            assert any(
                ev.get("level") == "INFO"
                and ev.get("message") == "spellcheck unavailable"
                and ev.get("fields", {}).get("reason") == "NoLanguage"
                for ev in group_events
            ), f"Expected INFO spellcheck unavailable reason=NoLanguage in {group}"
        assert len(loads) == 0, f"Expected no spellcheck-load without dictionaries, found {len(loads)}"
        assert len(checks) == 0, f"Expected no spellcheck-check without dictionaries, found {len(checks)}"
    elif case == "spellcheck-menu-smoke":
        assert discovers, "Missing spellcheck-discover{backend=linux}"
        assert any(
            ev.get("level") == "DEBUG"
            and ev.get("message") == "spellcheck discovery finished"
            and type(ev.get("fields", {}).get("count")) is int
            and ev["fields"]["count"] >= 1
            for g in discovers
            for ev in events(g)
        ), "Missing spellcheck-discover finished event with count >= 1"
        assert len(loads) == 1, (
            f"Expected exactly 1 spellcheck-load{{backend=linux}} group for English, found {len(loads)}"
        )
        assert any(
            ev.get("level") == "DEBUG"
            and ev.get("message") == "spellcheck dictionary load finished"
            and ev.get("fields", {}).get("result") == "available"
            and type(ev.get("fields", {}).get("elapsed_us")) is int
            and ev["fields"]["elapsed_us"] >= 0
            for ev in events(loads[0])
        ), "Missing available load result and elapsed_us in menu case"
        assert checks, "Missing spellcheck-check{backend=linux} in menu case"
        for group in checks:
            assert any(
                ev.get("level") == "DEBUG"
                and ev.get("message") == "spellcheck check finished"
                and type(ev.get("fields", {}).get("count")) is int
                and ev["fields"]["count"] >= 1
                for ev in events(group)
            ), f"Missing spellcheck-check count >= 1 in {group}"
        suggestions = None
        if menu_json is not None:
            menu_data = json.loads(Path(menu_json).read_text(encoding="utf-8"))
            suggestions = check_menu(menu_data)
            spellcheck_rows = [
                json.dumps(row, ensure_ascii=False)
                for row in records
                if (
                    (row["kind"] == "group-start" and row["name"].startswith("spellcheck-"))
                    or (
                        row["kind"] == "line"
                        and groups.get(row.get("group"), {}).get("name", "").startswith("spellcheck-")
                    )
                )
            ]
            spellcheck_diag = [
                line
                for path in diagnostic_paths
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
                if "spellcheck" in line.casefold()
            ]
            for word in suggestions:
                for raw in spellcheck_rows:
                    assert not _whole_word_present(word, raw), "Suggestion leaked in spellcheck lifecycle trace"
                for line in spellcheck_diag:
                    assert not _whole_word_present(word, line), "Suggestion leaked in spellcheck diagnostic log"
        assert suggests, "Missing spellcheck-suggest{backend=linux}"
        suggest_counts = [
            ev["fields"]["count"]
            for g in suggests
            for ev in events(g)
            if ev.get("level") == "DEBUG"
            and ev.get("message") == "spellcheck suggestions finished"
            and type(ev.get("fields", {}).get("count")) is int
        ]
        assert any(1 <= c <= 5 for c in suggest_counts), (
            f"Expected spellcheck-suggest count in 1..5, got {suggest_counts}"
        )
        if suggestions is not None:
            assert len(suggestions) in suggest_counts, (
                f"AT-SPI menu suggestion count {len(suggestions)} does not match trace counts {suggest_counts}"
            )
    else:
        raise AssertionError(f"Unknown Linux spellcheck case: {case}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    underline = sub.add_parser("underline")
    underline.add_argument("on_png", type=Path)
    underline.add_argument("off_png", type=Path)
    underline.add_argument("--label", default="field")
    underline.add_argument("--password-on", type=Path)
    underline.add_argument("--password-off", type=Path)

    menu = sub.add_parser("menu")
    menu.add_argument("menu_json", type=Path)

    logs = sub.add_parser("logs")
    logs.add_argument("case")
    logs.add_argument("home", type=Path)
    logs.add_argument("manifest", type=Path)
    logs.add_argument("--extra-marker", action="append", default=[])
    logs.add_argument("--menu-json", type=Path)

    args = parser.parse_args()
    if args.command == "underline":
        print(
            check_underline(
                args.on_png,
                args.off_png,
                label=args.label,
                password_on=args.password_on,
                password_off=args.password_off,
            )
        )
    elif args.command == "menu":
        suggestions = check_menu(json.loads(args.menu_json.read_text(encoding="utf-8")))
        print(
            f"Verified spelling menu: {len(suggestions)} suggestion(s), "
            f"then {IGNORE_ITEM}, then {LEARN_ITEM}, then standard text actions."
        )
    elif args.command == "logs":
        check_logs(
            args.case,
            args.home,
            args.manifest,
            extra_markers=args.extra_marker,
            menu_json=args.menu_json,
        )
        print(f"Verified spellcheck Linux logs and privacy for {args.case}.")


if __name__ == "__main__":
    main()
