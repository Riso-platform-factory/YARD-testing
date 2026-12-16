"""Check the settings file and schema produced by the desktop tour."""

import json
from pathlib import Path
import sys
from urllib.parse import unquote

TOUR = "settings_editor_tour"
GREETING = "Runner-fixture-greeting"
RELOADED = "Runner-fixture-reloaded"
SCHEMA_LINK = "./settings.schema.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def require(condition, detail):
    if not condition:
        raise SystemExit(detail)


def verify_schema(schema):
    properties = schema["properties"]
    section = properties[TOUR]
    require(section["title"] == "Settings editor tour", "Tour section title is missing.")
    fields = section["properties"]
    require(set(fields) == {"advanced", "greeting", "page_size", "preview", "sort"},
            "The tour schema has unexpected fields.")
    for name, help_text in {
        "advanced": "Options kept in the settings file.",
        "greeting": "The greeting shown to the user.",
        "page_size": "Items to show per page.",
        "preview": "Show the preview pane.",
        "sort": "The order in which items appear.",
    }.items():
        require(fields[name]["description"] == help_text, f"Missing schema help for {name}.")
    number = fields["page_size"]
    require((number["type"], number["minimum"], number["maximum"]) == ("integer", 1, 100),
            "Page size bounds differ from the tour contract.")
    sort = fields["sort"]
    if "$ref" in sort:
        pointer = unquote(sort["$ref"].removeprefix("#/"))
        sort = schema
        for token in pointer.split("/"):
            sort = sort[token.replace("~1", "/").replace("~0", "~")]
    require(set(sort["enum"]) == {"name", "date"}, "Sort schema has unexpected choices.")
    require(properties["theme"]["title"] == "Theme", "Theme schema is missing.")
    require(properties["network"]["title"] == "Network", "Network schema is missing.")
    require(properties["$schema"]["type"] == "string", "The schema link property is missing.")


def main():
    operation, home, *args = sys.argv[1:]
    path = Path(home) / "config/settings.json"
    if operation == "schema":
        verify_schema(read(path.with_name("settings.schema.json")))
    elif operation == "seed":
        path.parent.mkdir(parents=True, exist_ok=True)
        seeds = {
            "page": {TOUR: {"page_size": 25, "greeting": GREETING, "preview": True, "sort": "date"}},
            "schema": {"$schema": SCHEMA_LINK},
            "theme": {"theme": {"mode": "dark"}},
        }
        write(path, seeds[args[0]])
    elif operation == "reload":
        require(not path.exists(), "Expected no file before the external reload fixture.")
        path.parent.mkdir(parents=True, exist_ok=True)
        write(path, {TOUR: {"advanced": {"flag": True}, "greeting": RELOADED}})
    else:
        data = read(path)
        expected = {
            "edits": {TOUR: {"preview": True, "sort": "date", "page_size": 25, "greeting": GREETING}},
            "sort": {TOUR: {"sort": "date"}},
            "page": {TOUR: {"page_size": 25, "greeting": GREETING, "preview": True, "sort": "date"}},
            "reset": {TOUR: {"greeting": GREETING, "preview": True, "sort": "date"}},
            "schema-link": {"$schema": SCHEMA_LINK, TOUR: {"preview": True}},
            "mode": {"theme": {"mode": "light"}},
            "font": {"theme": {"mode": "light", "ui_font_size": 18}},
            "density": {"theme": {"mode": "light", "ui_density": "compact"}},
        }[operation]
        require(data == expected, f"Unexpected settings.json contents for {operation}.")
    print(f"Settings file observation: {operation} verified.")


if __name__ == "__main__":
    main()
