"""OCR prompt helpers, tab-order checks, and lifecycle verification for tab-close."""

from collections import defaultdict
import csv
import io
import json
from pathlib import Path
import re
import subprocess
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import iter_lifecycle_lines

PROMPT = ("Close this tab?", "Close", "Cancel")
INITIAL_TABS = [
    "Alpha",
    "Beta",
    "gamma",
    "Ask first",
    "Keep open",
    "A tab title that is too long to fit in the tab bar",
]


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.casefold().replace("’", "'").replace("'", ""))


def find_prompt_button(tsv, answer):
    lines = defaultdict(list)
    for word in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if word.get("level") == "5" and tokens(word.get("text", "")):
            key = tuple(word[field] for field in ("page_num", "block_num", "par_num", "line_num"))
            lines[key].append(word)

    def boxes(label, *, button_row=False):
        wanted = tokens(label)
        target = " ".join(wanted)
        for line in lines.values():
            words = [(token, word) for word in line for token in tokens(word["text"])]
            for index in range(len(words) - len(wanted) + 1):
                part = words[index:index + len(wanted)]
                observed = [token for token, _ in part]
                if observed != wanted:
                    actual = " ".join(observed)
                    if (not button_row or len(words) != len(wanted)
                            or len(actual) != len(target)
                            or sum(a != b for a, b in zip(actual, target)) != 1):
                        continue
                if wanted == ["close"] and index + 1 < len(words) and words[index + 1][0] == "this":
                    continue
                left = min(int(word["left"]) for _, word in part)
                top = min(int(word["top"]) for _, word in part)
                right = max(int(word["left"]) + int(word["width"]) for _, word in part)
                bottom = max(int(word["top"]) + int(word["height"]) for _, word in part)
                # Both close-guard and tab-close capture at 200%.
                yield (left + right) // 4, (top + bottom) // 4

    prompts = list(boxes(PROMPT[0]))
    if len(prompts) != 1:
        raise ValueError(f"expected one {PROMPT[0]!r}, found {len(prompts)}")
    px, py = prompts[0]
    points = {PROMPT[0]: prompts[0]}
    for label in PROMPT[1:]:
        found = [
            pt for pt in boxes(label, button_row=True)
            if pt[1] > py
        ]
        if len(found) != 1:
            raise ValueError(f"expected one button {label!r} below prompt, found {len(found)}")
        points[label] = found[0]
    button_points = [points[label] for label in PROMPT[1:]]
    button_ys = [pt[1] for pt in button_points]
    if max(button_ys) - min(button_ys) > 12:
        raise ValueError(f"prompt buttons are not on one horizontal row: {points}")
    button_xs = [pt[0] for pt in button_points]
    if any(left >= right for left, right in zip(button_xs, button_xs[1:])):
        raise ValueError(f"prompt buttons are out of order: {points}")
    return points[answer]


def check_prompt(engine, image, answer):
    tsv = subprocess.check_output(
        [engine, str(image), "stdout", "--psm", "11", "tsv"],
        encoding="utf-8",
        stderr=subprocess.DEVNULL,
        timeout=8,
    )
    image.with_name(image.stem + "-screen.tsv").write_text(tsv, encoding="utf-8")
    x, y = find_prompt_button(tsv, answer)
    print(f"{x} {y}")


def load_trace(home):
    groups = {}
    group_order = []
    events_by_group = defaultdict(list)
    for raw in iter_lifecycle_lines(Path(home) / "logs"):
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if row.get("kind") == "group-start":
            groups[row["id"]] = row
            group_order.append(row)
        elif row.get("kind") == "line":
            events_by_group[row.get("group")].append(row)
    return group_order, groups, events_by_group


def _tab_close_groups(group_order, node, by):
    return [
        g for g in group_order
        if g.get("name") == "tab-close"
        and g.get("fields", {}).get("node") == node
        and g.get("fields", {}).get("by") == by
    ]


def verify_trace(home):
    group_order, _, events_by_group = load_trace(home)
    errors = []

    gamma = _tab_close_groups(group_order, "gamma", "key")
    if not any(
        any(e.get("level") == "INFO" for e in events_by_group[g["id"]])
        for g in gamma
    ):
        errors.append(f"Missing INFO refusal in tab-close{{node=gamma, by=key}}; groups={gamma}")

    ask = _tab_close_groups(group_order, "ask", "key")
    ask_cancel = False
    ask_allow = False
    for g in ask:
        evs = events_by_group[g["id"]]
        has_prompted = any(e.get("level") == "DEBUG" and "prompted" in (e.get("message") or "") for e in evs)
        has_denied = any(
            e.get("level") == "DEBUG"
            and "guard answered" in (e.get("message") or "")
            and e.get("fields", {}).get("allowed") is False
            for e in evs
        )
        has_allowed = any(
            e.get("level") == "DEBUG"
            and "guard answered" in (e.get("message") or "")
            and e.get("fields", {}).get("allowed") is True
            for e in evs
        )
        has_refused = any(
            e.get("level") == "INFO"
            and "tab close refused" in (e.get("message") or "")
            and e.get("fields", {}).get("node") == "ask"
            for e in evs
        )
        has_closed = any(
            e.get("level") == "DEBUG"
            and (e.get("message") or "") == "tab close"
            and e.get("fields", {}).get("node") == "ask"
            for e in evs
        )
        if has_prompted and has_denied and has_refused:
            ask_cancel = True
        if has_prompted and has_allowed and has_closed:
            ask_allow = True
    if not ask_cancel:
        errors.append(f"Missing Cancel sequence (prompted, allowed=false, tab close refused) in tab-close{{node=ask, by=key}}; groups={ask}")
    if not ask_allow:
        errors.append(f"Missing Close sequence (prompted, allowed=true, tab close) in tab-close{{node=ask, by=key}}; groups={ask}")

    refuse = _tab_close_groups(group_order, "refuse", "key")
    if not any(
        any(
            e.get("level") == "INFO"
            and "tab close refused" in (e.get("message") or "")
            and e.get("fields", {}).get("node") == "refuse"
            for e in events_by_group[g["id"]]
        )
        for g in refuse
    ):
        errors.append(f"Missing INFO 'tab close refused' in tab-close{{node=refuse, by=key}}; groups={refuse}")

    for closed_node in ("alpha", "beta"):
        closed_groups = _tab_close_groups(group_order, closed_node, "key")
        if not any(
            any(
                e.get("level") == "DEBUG"
                and (e.get("message") or "") == "tab close"
                and e.get("fields", {}).get("node") == closed_node
                for e in events_by_group[g["id"]]
            )
            for g in closed_groups
        ):
            errors.append(f"Missing DEBUG 'tab close' in tab-close{{node={closed_node}, by=key}}; groups={closed_groups}")

    reopen_groups = [g for g in group_order if g.get("name") == "tab-reopen"]
    reopened = []
    saw_empty = False
    for g in reopen_groups:
        for e in events_by_group[g["id"]]:
            msg = e.get("message") or ""
            if e.get("level") == "DEBUG" and msg == "tab reopened":
                reopened.append(e.get("fields", {}).get("node"))
            if e.get("level") == "INFO" and msg == "no closed tabs":
                saw_empty = True
    if reopened != ["beta", "alpha", "ask"]:
        errors.append(f"Expected reopened tabs ['beta', 'alpha', 'ask'], got {reopened}")
    if not saw_empty:
        errors.append("Missing INFO 'no closed tabs' inside tab-reopen.")

    if errors:
        raise AssertionError("; ".join(errors))
    return (
        "Verified tab-close refusals (gamma, ask Cancel, refuse), "
        "ask Close, alpha/beta close, LIFO reopen ['beta', 'alpha', 'ask'], and 'no closed tabs'."
    )


def verify_tabs_snapshot(path, expected):
    actual = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if actual != expected:
        raise AssertionError(f"{path}: expected tabs {expected}, got {actual}")


def trace_check(case_dir):
    case_dir = Path(case_dir)
    detail = verify_trace(case_dir / "home")
    snapshots = [
        ("tabs-initial.json", INITIAL_TABS),
        ("tabs-after-gamma.json", INITIAL_TABS),
        ("tabs-after-ask-cancel.json", INITIAL_TABS),
        ("tabs-after-ask-close.json", [t for t in INITIAL_TABS if t != "Ask first"]),
        ("tabs-after-refuse.json", [t for t in INITIAL_TABS if t != "Ask first"]),
        ("tabs-after-alpha-close.json", [t for t in INITIAL_TABS if t not in ("Ask first", "Alpha")]),
        ("tabs-after-beta-close.json", [t for t in INITIAL_TABS if t not in ("Ask first", "Alpha", "Beta")]),
        ("tabs-after-reopen-1.json", [t for t in INITIAL_TABS if t not in ("Ask first", "Alpha")]),
        ("tabs-after-reopen-2.json", [t for t in INITIAL_TABS if t != "Ask first"]),
        ("tabs-after-reopen-3.json", INITIAL_TABS),
        ("tabs-after-reopen-4.json", INITIAL_TABS),
    ]
    for name, expected in snapshots:
        snap = case_dir / name
        if snap.is_file():
            verify_tabs_snapshot(snap, expected)
    return detail


def main():
    cmd, *args = sys.argv[1:]
    if cmd == "prompt":
        check_prompt(args[0], Path(args[1]), args[2])
    elif cmd == "trace":
        print(trace_check(args[0]))
    elif cmd == "tabs-equal":
        verify_tabs_snapshot(args[0], json.loads(args[1]))
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
