"""Shared readers for rotated YARD log files and cargo test logs."""
from pathlib import Path


def decode_log_bytes(raw):
    """Decode UTF-16 (with/without BOM) or UTF-8 (with/without BOM) log bytes."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    if len(raw) >= 2 and b"\x00" in raw:
        sample = raw[:4096]
        even_nulls = sample[0::2].count(0)
        odd_nulls = sample[1::2].count(0)
        half = max(1, len(sample) // 2)
        if odd_nulls > half * 0.3 and even_nulls < half * 0.1:
            return raw.decode("utf-16-le", errors="replace")
        if even_nulls > half * 0.3 and odd_nulls < half * 0.1:
            return raw.decode("utf-16-be", errors="replace")
    return raw.decode("utf-8", errors="replace")


def read_log_text(path):
    """Read a log file that may be UTF-8 or UTF-16 (with or without BOM)."""
    return decode_log_bytes(Path(path).read_bytes())


def lifecycle_paths(logs_dir_or_path):
    """Return existing lifecycle trace paths oldest-first: lifecycle.old.jsonl, then lifecycle.jsonl."""
    path = Path(logs_dir_or_path)
    if path.name in ("lifecycle.jsonl", "lifecycle.old.jsonl"):
        logs_dir = path.parent
    else:
        logs_dir = path
    return [
        candidate
        for candidate in (logs_dir / "lifecycle.old.jsonl", logs_dir / "lifecycle.jsonl")
        if candidate.is_file()
    ]


def iter_lifecycle_lines(logs_dir_or_path):
    """Yield lifecycle trace lines oldest-first without buffering rotated files."""
    for path in lifecycle_paths(logs_dir_or_path):
        with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
            for line in stream:
                yield line.rstrip("\r\n")


def read_lifecycle_lines(logs_dir_or_path):
    """Read lifecycle trace lines oldest-first (lifecycle.old.jsonl then lifecycle.jsonl)."""
    return list(iter_lifecycle_lines(logs_dir_or_path))


def checked_running_lines(records):
    """Check only events logged directly in app-running, outside startup and shutdown."""
    running = {r['id'] for r in records if r.get('kind') == 'group-start' and r.get('name') == 'app-running'}
    if not running:
        raise ValueError('Missing app-running group')
    lines = [r for r in records if r.get('kind') == 'line' and r.get('group') in running]
    for line in lines:
        if line.get('level') in ('WARN', 'ERROR'):
            raise ValueError(f"Unexpected {line['level']} in app-running at {line.get('target')}")
    return lines


def read_lifecycle_text(logs_dir_or_path):
    """Read lifecycle trace text oldest-first (lifecycle.old.jsonl then lifecycle.jsonl)."""
    return "\n".join(
        path.read_text(encoding="utf-8-sig", errors="replace")
        for path in lifecycle_paths(logs_dir_or_path)
    )


def diagnostic_paths(logs_dir_or_path, name="yard.log"):
    """Return existing diagnostic log paths oldest-first: <name>.old, then <name>."""
    path = Path(logs_dir_or_path)
    if path.name in (name, f"{name}.old"):
        base_dir = path.parent
    else:
        base_dir = path
    return [
        candidate
        for candidate in (base_dir / f"{name}.old", base_dir / name)
        if candidate.is_file()
    ]


def iter_diagnostic_lines(logs_dir_or_path, name="yard.log"):
    """Yield diagnostic log lines oldest-first (<name>.old then <name>)."""
    for path in diagnostic_paths(logs_dir_or_path, name):
        with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
            for line in stream:
                yield line.rstrip("\r\n")


def read_diagnostic_lines(logs_dir_or_path, name="yard.log"):
    """Read diagnostic log lines oldest-first (<name>.old then <name>)."""
    return list(iter_diagnostic_lines(logs_dir_or_path, name))


def read_diagnostic_text(logs_dir_or_path, name="yard.log"):
    """Read diagnostic log text oldest-first (<name>.old then <name>)."""
    return "\n".join(
        path.read_text(encoding="utf-8-sig", errors="replace")
        for path in diagnostic_paths(logs_dir_or_path, name)
    )
