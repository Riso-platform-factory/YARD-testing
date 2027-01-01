"""Summarize desktop observations and audit settings-value privacy."""

from pathlib import Path


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    observations = {
        "settings-open": "Ctrl+, opened Settings and the tour section showed its controls.",
        "settings-edit": "The switch, choice, Enter, and blur edits persisted and exposed reset controls.",
        "settings-sort-keys": "Enter saved the choice. Escape closed the menu and restored focus.",
        "settings-invalid-number": "The editor showed a range error and preserved the saved page size.",
        "settings-reset": "The page size returned to 10 and only its override was removed.",
        "settings-file-reload": "The page reloaded the external file, showing the nested Advanced Flag control and reset action.",
        "settings-schema": "The schema contained the tour help, field bounds, choices, and built-in sections.",
        "settings-builtins": "The theme changed, both nullable overrides were removed, and Proxy was editable.",
        "settings-theme-preview": "Light highlight changed surface pixels without a write; Escape restored them; Enter saved theme.light; Dark highlight left the light surface unchanged.",
    }
    for row in cases:
        if row["status"] == "PASS" and row["case"] in observations:
            row["detail"] += " " + observations[row["case"]]
        directory = report.ROOT / row["case"]
        schema = directory / "home/config/settings.schema.json"
        if schema.is_file():
            row["evidence"].append(schema.relative_to(report.ROOT).as_posix())
        if row['case'] == 'settings-theme-preview':
            for path in sorted(directory.glob('theme-preview-*.json')):
                row['evidence'].append(path.relative_to(report.ROOT).as_posix())
            for path in sorted(directory.glob('*.settings.json')):
                row['evidence'].append(path.relative_to(report.ROOT).as_posix())

        logs = Path("home/logs")
        for path in (logs / "lifecycle.old.jsonl", logs / "lifecycle.jsonl", logs / "yard.log.old", logs / "yard.log"):
            log = directory / path
            if log.is_file() and "Runner-fixture-" in log.read_text(encoding="utf-8", errors="replace"):
                row["status"] = "FAIL"
                row["detail"] += f" A settings fixture value leaked into {path.name}."
    return cases
