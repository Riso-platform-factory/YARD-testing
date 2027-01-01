"""Check the settings file and schema produced by the desktop tour."""

import json
import importlib.util
from pathlib import Path
import sys
from urllib.parse import unquote

TOUR = "settings_editor_tour"
GREETING = "Runner-fixture-greeting"
RELOADED = "Runner-fixture-reloaded"
SCHEMA_LINK = "./settings.schema.json"
PREVIEW_STEPS = ('01-appearance', '02-light-open', '03-light-highlight', '04-light-escape',
                 '05-light-reopen', '06-light-highlight', '07-light-enter',
                 '08-dark-open', '09-dark-highlight', '10-dark-escape')
LIGHT_A, LIGHT_B = 'AAA Preview Light A', 'AAA Preview Light B'
DARK_A, DARK_B = 'AAA Preview Dark A', 'AAA Preview Dark B'
BASE_RGB, PREVIEW_RGB = (238, 221, 204), (204, 238, 221)


def seed_preview(home):
    config = Path(home) / 'config'
    require(not config.exists(), 'Theme preview requires a fresh home.')
    (config / 'themes').mkdir(parents=True)
    write(config / 'settings.json', {'theme': {'mode': 'light', 'light': LIGHT_A, 'dark': DARK_A}})
    (Path(home).parent / 'theme-preview-before.json').write_bytes((config / 'settings.json').read_bytes())
    themes = []
    for name, appearance, color in ((LIGHT_A, 'light', '#eeddccff'),
                                    (LIGHT_B, 'light', '#cceeddff'),
                                    (DARK_A, 'dark', '#1a2430ff'),
                                    (DARK_B, 'dark', '#334455ff')):
        style = {key: color for key in ('background', 'panel.background', 'surface.background',
                                        'elevated_surface.background', 'editor.background')}
        style['text'] = '#202020ff' if appearance == 'light' else '#ffffffff'
        themes.append(dict(name=name, appearance=appearance, style=style))
    write(config / 'themes/preview.json', dict(name='Preview fixtures', author='YARD testing', themes=themes))


def preview_observation(home, step, image):
    require(step in PREVIEW_STEPS, 'Unknown preview step.')
    home, image = Path(home), Path(image)
    before = (home.parent / 'theme-preview-before.json').read_bytes()
    actual = (home / 'config/settings.json').read_bytes()
    image.with_suffix('.settings.json').write_bytes(actual)
    committed = PREVIEW_STEPS.index(step) >= PREVIEW_STEPS.index('07-light-enter')
    if committed:
        expected = json.loads(before)
        expected['theme']['light'] = LIGHT_B
        require(json.loads(actual) == expected, 'Enter did not persist only theme.light.')
        saved = home.parent / 'theme-preview-committed.json'
        if step == '07-light-enter':
            saved.write_bytes(actual)
        else:
            require(actual == saved.read_bytes(), 'The inactive Dark list changed settings bytes.')
    else:
        require(actual == before, 'Preview or Escape changed settings.json bytes.')

    # Reuse the repository's dependency-free PNG decoder on both desktop runners.
    spec = importlib.util.spec_from_file_location('preview_png', Path(__file__).parents[1] / 'theme-color-registry/checks.py')
    png = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(png)
    width, height, channels, rows = png.read_png(image)
    state_path = home.parent / 'theme-preview-surface.json'

    def matches(x, y, color):
        return all(max(abs(a - b) for a, b in zip(png.pixel_rgb(rows, channels, x + dx, y + dy), color)) <= 3
                   for dx in range(0, 9, 2) for dy in range(0, 9, 2))

    if step == '01-appearance':
        # The lower left Settings surface is outside the theme popover on the right.
        points = [(x, y) for y in range(height * 55 // 100, height * 85 // 100, 10)
                  for x in range(width * 4 // 100, width * 20 // 100, 10)
                  if matches(x, y, BASE_RGB)]
        require(points, 'No configured-theme surface found outside the theme list.')
        write(state_path, dict(width=width, height=height, points=points[:20]))
    state = read(state_path)
    require((width, height) == (state['width'], state['height']), 'Window dimensions changed during preview.')
    color = PREVIEW_RGB if committed or step in ('03-light-highlight', '06-light-highlight') else BASE_RGB
    require(all(matches(x, y, color) for x, y in state['points']),
            f'{step}: window surface does not match expected theme {color}.')
    if step == '09-dark-highlight':
        ow, oh, oc, opened = png.read_png(image.with_name('08-dark-open.png'))
        require((ow, oh) == (width, height), 'Dark menu screenshots have different dimensions.')
        changed = sum(max(abs(a - b) for a, b in zip(png.pixel_rgb(rows, channels, x, y),
                                                    png.pixel_rgb(opened, oc, x, y))) > 8
                      for y in range(height // 10, height * 9 // 10, 4)
                      for x in range(width * 4 // 10, width * 98 // 100, 4))
        require(changed >= 50, 'Down did not visibly move the Dark menu highlight.')
    print(f'PASS {step}: surface RGB={color}; settings bytes {"committed" if committed else "unchanged"}; {image.name}.')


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
    if operation == "preview-seed":
        seed_preview(home)
    elif operation == "preview":
        preview_observation(home, *args)
        return
    elif operation == "schema":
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
