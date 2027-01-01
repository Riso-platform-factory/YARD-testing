"""OCR coordinates and whole-run lifecycle assertions for the close tour."""

import csv
from collections import defaultdict
import io
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from results import trace_lines


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.casefold().replace("’", "'").replace("'", ""))


PROMPT = ("Save changes?", "Save", "Don't Save", "Cancel")


def screen(engine, image, *expected, answer=None):
    tsv = subprocess.check_output(
        [engine, str(image), "stdout", "--psm", "11", "tsv"],
        encoding="utf-8", stderr=subprocess.DEVNULL, timeout=8,
    )
    image.with_name(image.stem + "-screen.tsv").write_text(tsv, encoding="utf-8")
    lines = defaultdict(list)
    for word in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if word["level"] == "5" and tokens(word["text"]):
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
                    # The runner has read "Cancel" as "Caneel". Allow one
                    # substituted character across a standalone button row.
                    actual = " ".join(observed)
                    if (not button_row or len(words) != len(wanted)
                            or len(actual) != len(target)
                            or sum(a != b for a, b in zip(actual, target)) != 1):
                        continue
                if wanted == ["save"] and (
                    (index and words[index - 1][0] == "dont")
                    or (index + 1 < len(words) and words[index + 1][0] == "changes")
                ):
                    continue
                left = min(int(word["left"]) for _, word in part)
                top = min(int(word["top"]) for _, word in part)
                right = max(int(word["left"]) + int(word["width"]) for _, word in part)
                bottom = max(int(word["top"]) + int(word["height"]) for _, word in part)
                # Both drivers capture at 200%.
                yield (left + right) // 4, (top + bottom) // 4

    prompt = list(boxes("Save changes?")) if "Save changes?" in expected else []
    points = {}
    for label in expected:
        button_row = bool(answer and label in PROMPT[1:])
        found = list(boxes(label.removeprefix("!"), button_row=button_row))
        if len(prompt) == 1 and button_row:
            # GPUI draws the answers in a row below the question at the bottom right.
            # The card's own Save button can still be readable above the prompt.
            _, y = prompt[0]
            found = [(px, py) for px, py in found if py > y]
        if label.startswith("!"):
            if found:
                raise SystemExit(f"{image.name}: unexpected {label[1:]!r}")
        elif len(found) != 1:
            raise SystemExit(f"{image.name}: expected one {label!r}, found {len(found)}")
        else:
            points[label] = found[0]
    if answer:
        button_points = [points[label] for label in PROMPT[1:]]
        button_ys = [pt[1] for pt in button_points]
        if max(button_ys) - min(button_ys) > 12:
            raise SystemExit(f"{image.name}: prompt buttons are not on one horizontal row")
        button_xs = [pt[0] for pt in button_points]
        if any(left >= right for left, right in zip(button_xs, button_xs[1:])):
            raise SystemExit(f"{image.name}: prompt buttons are out of order")
        print(*points[answer])
    elif len(points) == 1:
        print(*next(iter(points.values())))


def prepare(home):
    settings = home / "config/settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"extensions": {"close_tour": False}}), encoding="utf-8")


def verify(home, case):
    path = home / "logs/lifecycle.jsonl"
    edits, guards, outcomes, quit_outcomes, prompts, quit_intents = [], [], [], [], [], []
    for number, (_, group), line in trace_lines(path):
        fields = group["fields"]
        name = group["name"]
        if line is None:
            if name == "prompt":
                prompts.append(number)
            if fields.get("intent") == "Quit":
                quit_intents.append(number)
            continue
        message = line["message"]
        if name == "window-edited" and fields.get("extension") == "close_tour":
            if fields.get("edited") is True:
                edits.append(fields["window"])
        if name == "close-tour-guard":
            guards.append((fields["intent"], fields["window"]))
        if name == "window-close-request" and line["fields"].get("extension") == "close_tour":
            if message == "allowed" or (message == "cancelled" and line["level"] == "INFO"):
                outcomes.append((fields["intent"], message))
        if name == "app-quit" and message in ("quitting", "cancelled"):
            quit_outcomes.append(message)

    if case == "close-save-last":
        valid = (
            len(edits) == 1
            and guards == [("CloseWindow", edits[0])] * 2
            and outcomes == [("CloseWindow", "cancelled"), ("CloseWindow", "allowed")]
            and not quit_intents
        )
    elif case == "quit-two-windows":
        # The original window is edited first. Ctrl+Q is sent from the second window both times.
        valid = (
            len(edits) == 2 and edits[0] != edits[1]
            and guards == [("Quit", window) for window in [edits[1], edits[0]] * 2]
            and quit_outcomes == ["cancelled", "quitting"]
        )
    else:
        valid = not guards and not prompts
    detail = (f"{path.name}: edited windows {edits}, guard passes {guards}, "
              f"close outcomes {outcomes}, quit outcomes {quit_outcomes}, prompt lines {prompts}")
    if not valid:
        raise SystemExit(f"{case}: unexpected lifecycle sequence. {detail}")
    print(detail)


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "screen":
        screen(args[0], Path(args[1]), *args[2:])
    elif command == "prompt":
        screen(args[0], Path(args[1]), *PROMPT, answer=args[2])
    elif command == "prepare":
        prepare(Path(args[0]))
    elif command == "verify":
        verify(Path(args[0]), args[1])
    else:
        raise SystemExit(f"Unknown check {command!r}")
