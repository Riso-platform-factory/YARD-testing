"""Inspect the tour profile and rendered localized copy."""

import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata


def normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().replace("…", "...").split())


def screen(engine, image, language, expected, segmentation="11"):
    output = subprocess.check_output(
        [engine, image, "stdout", "-l", language, "--psm", segmentation],
        encoding="utf-8", stderr=subprocess.DEVNULL, timeout=10,
    )
    Path(image).with_suffix(".txt").write_text(output, encoding="utf-8")
    lines = {normalize(line) for line in output.splitlines()}
    # OCR can merge the digit with the noun or read a leading 0/1 as O/I/l.
    # Only normalize complete English count lines, preserving singular/plural.
    counts = set()
    if language == "eng":
        digits = {"o": "0", "i": "1", "l": "1"}
        for line in lines:
            match = re.fullmatch(r"([0125oil])\s*(items?)", line)
            if match:
                digit, noun = match.groups()
                counts.add(f"{digits.get(digit, digit)} {noun}")
    if language == 'vie':
        for line in lines:
            match = re.fullmatch(r'([0125oil])\s*mục', line)
            if match:
                counts.add({'o':'0','i':'1','l':'1'}.get(match[1],match[1])+' mục')
    missing = [text for text in expected if normalize(text) not in lines | counts]
    if missing and language=='vie' and segmentation=='11':
        return screen(engine,image,language,expected,segmentation='6')
    if missing:
        raise SystemExit(f"{Path(image).name}: OCR missing {missing!r}. See the paired OCR text.")
    print(f"{Path(image).name}: OCR verified {len(expected)} localized text lines.")


def fixture(source, locale):
    tour = Path(source) / "examples/i18n_tour"
    catalog = json.loads((tour / "locales" / f"{locale}.json").read_text(encoding="utf-8"))
    # Read the interpolation input from the pinned tour, keeping the author's
    # example data out of the harness and the text of its checks.
    code = (tour / "src/lib.rs").read_text(encoding="utf-8")
    match = re.search(r'&\[\("name", "([^"]+)"\)\]', code)
    if match is None:
        raise SystemExit("Could not find the welcome interpolation fixture in the tour.")
    return catalog["welcome"].format(name=match[1])


def profile(operation, home, locale):
    path = Path(home) / "config/settings.json"
    value = None if locale == "system" else locale
    if operation == "seed":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"language": {"locale": value}}), encoding="utf-8")
    elif json.loads(path.read_text(encoding="utf-8"))["language"]["locale"] != value:
        raise SystemExit(f"settings.json has the wrong language choice; expected {locale}.")
    print(f"Settings file observation: language choice {locale}.")


def main():
    operation, *args = sys.argv[1:]
    if operation in {"screen", "line"}:
        screen(*args[:3], args[3:], segmentation="7" if operation == "line" else "11")
    elif operation == "greeting":
        engine, image, source, locale = args
        catalog = json.loads((Path(source) / f"examples/i18n_tour/locales/{locale}.json").read_text(
            encoding="utf-8"
        ))
        counts = ["0 items", "1 item", "2 items", "5 items"] if locale == "en" else [
            "0 mục", "1 mục", "2 mục", "5 mục"
        ]
        screen(engine, image, "eng" if locale == "en" else "vie",
               [catalog["greeting"], fixture(source, locale), *counts])
    else:
        profile(operation, *args)


if __name__ == "__main__":
    main()
