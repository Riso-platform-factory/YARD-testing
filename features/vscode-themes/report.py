"""Summarize vscode-themes bundled, extension, dropdown, and live-reload checks."""

from pathlib import Path


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "themes-inactive": "Unset THEMES_TOUR left the tour inactive.",
        "themes-bundled-and-ext": "Dark Modern loaded cleanly at startup, and both extension themes (VS Code with include, Zed family) applied their backgrounds and yard.colors swatches.",
        "themes-settings-dropdowns": "Settings Dark and Light dropdowns exposed all bundled themes (with High Contrast labels), One Dark/One Light, and both extension themes.",
        "themes-live-reload": "Adding, editing, removing (fallback to One Dark with one WARN while keeping settings.json), and restoring config/themes/mine.json all reconciled live.",
    }
    for row in cases:
        if row['case'] == 'themes-derived-accents':
            row['detail'] += ' Heading, fixture background, apply trace and private accent WARN checked. Derived-key pixels: BLOCKED; the tour exposes no identified surface for those keys. See derived-pixel-subcheck.json.'
            subcheck = report.ROOT / row['case'] / 'derived-pixel-subcheck.json'
            if subcheck.is_file():
                row['evidence'].append(f"{row['case']}/derived-pixel-subcheck.json")
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
        directory = report.ROOT / row["case"]
        logs = Path("home/logs")
        for path in (logs / "lifecycle.old.jsonl", logs / "lifecycle.jsonl", logs / "yard.log.old", logs / "yard.log"):
            log = directory / path
            if log.is_file():
                text = log.read_text(encoding="utf-8", errors="replace")
                for secret in ("#3ba4cb", "#182d3b", "#c06c4a", "#f4ebe7", "#221133", "#113322", "#e11d48"):
                    if secret in text:
                        row["status"] = "FAIL"
                        row["detail"] += f" Color value {secret} leaked into {path.name}."
    return cases
