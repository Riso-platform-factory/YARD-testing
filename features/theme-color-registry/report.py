"""Summarize theme-color-registry swatch pixel samples and audit log privacy."""

from pathlib import Path


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "colors-inactive": "Unset COLORS_TOUR left the tour inactive.",
        "colors-defaults": "Registered defaults matched One Dark (accent followed border_focused #47679e, badge #1e3a8a).",
        "colors-overrides": "Global border_focused override updated both swatches, [One Dark] scoped badge turned green, and removing overrides restored defaults.",
        "colors-invalid-and-light": "Invalid/unknown entries warned without leaking values, valid overrides still applied, and switching to light kept only the global border_focused override.",
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
        directory = report.ROOT / row["case"]
        logs = Path("home/logs")
        for path in (logs / "lifecycle.old.jsonl", logs / "lifecycle.jsonl", logs / "yard.log.old", logs / "yard.log"):
            log = directory / path
            if log.is_file():
                text = log.read_text(encoding="utf-8", errors="replace")
                for secret in ("not-a-color", "#f97316", "#16a34a"):
                    if secret in text:
                        row["status"] = "FAIL"
                        row["detail"] += f" Color value {secret} leaked into {path.name}."
    return cases
