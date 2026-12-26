"""Inspect the tour on the runner's active AT-SPI bus."""

import sys as _atspi_sys
from pathlib import Path as _AtspiPath
_atspi_sys.path.insert(0, str(_AtspiPath(__file__).resolve().parents[2] / 'scripts'))
from atspi_walk import skip_stale_node

import json
from pathlib import Path
import subprocess
import sys
import time

from checks import (ObservationError, ROLES, SAMPLE, check, describe, palette_state,
                    palette_plan, check_palette_scroll)

try:
    import pyatspi
    from gi.repository import GLib
except ImportError as error:
    print(f"AT-SPI runner dependency unavailable: {error}", file=sys.stderr)
    raise SystemExit(77) from None


@skip_stale_node
def walk(node, parent, rows, elements):
    if node is None:
        return
    node.clearCache()
    role = node.getRoleName()
    state = node.getState()
    row = {
        "id": len(rows),
        "native_id": next((index for index, seen in enumerate(elements) if seen == node), len(rows)),
        "parent": parent,
        "name": node.name or "",
        "role": role,
        "selected": state.contains(pyatspi.STATE_SELECTED),
        "focused": state.contains(pyatspi.STATE_FOCUSED),
    }
    if role in ROLES["linux"]["list"] + ROLES["linux"]["option"]:
        try:
            extent = node.queryComponent().getExtents(pyatspi.DESKTOP_COORDS)
            row['bounds'] = [extent.x, extent.y, extent.width, extent.height]
        except NotImplementedError:
            row['bounds'] = [0, 0, 0, 0]
    if role in ROLES["linux"]["tab"] + ROLES["linux"]["option"]:
        attributes = dict(item.split(":", 1) for item in node.getAttributes())
        for key, attribute in (("position", "posinset"), ("size", "setsize")):
            value = attributes.get(attribute, "")
            row[key] = int(value) if value.isdecimal() else value or None
    rows.append(row)
    elements.append(node)
    for child in node:
        walk(child, row["id"], rows, elements)


def snapshot(pid):
    desktop = pyatspi.Registry.getDesktop(0)
    for app in desktop:
        if app is None or app.get_process_id() != pid:
            continue
        app.clearCache()
        for root in app:
            if root is not None:
                rows, elements = [], []
                walk(root, None, rows, elements)
                return rows, elements
    return [], []


def observe(pid, phase, ready, seconds=5):
    deadline = time.monotonic() + seconds
    rows, elements = [], []
    last_error = None
    while time.monotonic() < deadline:
        try:
            rows, elements = snapshot(pid)
            if rows and ready(rows):
                break
        except GLib.Error as error:
            last_error = str(error)
        time.sleep(0.15)
    Path(f"{phase}-atspi.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    if not rows:
        raise ObservationError(f"AT-SPI exposed no window for YARD PID {pid}. {last_error or ''}")
    return rows, elements


def named(rows, name, role=None):
    return next((row for row in rows if row["name"] == name
                 and (role is None or row["role"] in ROLES["linux"][role])), None)


def invoke(pid, label):
    rows, elements = observe(pid, f"before-{label.lower().replace(' ', '-')}",
                             lambda rows: named(rows, label, "button"))
    button = named(rows, label, "button")
    if not button or not elements[button["id"]].queryAction().doAction(0):
        raise ObservationError(f"Could not invoke AT-SPI push button {label!r}.")
    print(f"AT-SPI invoked {label!r}.", flush=True)


def key(shortcut):
    subprocess.run(["xdotool", "key", "--clearmodifiers", shortcut], check=True, timeout=5)


def palette_scroll(pid):
    def capture(phase, validate):
        def ready(rows):
            try:
                validate(rows)
                return True
            except ObservationError:
                return False
        rows, _ = observe(pid, f'palette-{phase}', ready)
        validate(rows)
        return rows

    key('ctrl+shift+p')
    key('ctrl+a')
    key('BackSpace')
    initial = capture('initial', lambda rows: palette_state('linux', rows))
    plan = palette_plan('linux', initial)
    print(f'OS observation [palette-initial] {len(palette_state("linux", initial)[0])} commands; '
          f'{plan["down"]} initially drawn; Down x{plan["down"]} selects an offscreen result.', flush=True)
    for _ in range(plan['down']):
        key('Down')
    capture('scrolled', lambda rows: check_palette_scroll('linux', 'scrolled', rows, initial))
    subprocess.run(['xdotool', 'type', '--clearmodifiers', '--delay', '30', plan['filter']],
                   check=True, timeout=5)
    capture('filtered', lambda rows: check_palette_scroll('linux', 'filtered', rows, initial))
    key('ctrl+a')
    key('BackSpace')
    capture('cleared', lambda rows: check_palette_scroll('linux', 'cleared', rows, initial))


def dialogs_and_alerts(pid):
    failures = []
    for phase, action, ready in (
        ("about", lambda: invoke(pid, "Open About"), lambda rows: named(rows, "About", "dialog")),
        ("about-closed", lambda: key("Escape"), lambda rows: not named(rows, "About", "dialog")),
        ("error-toast", lambda: invoke(pid, "Show error toast"),
         lambda rows: named(rows, "Error from the tour")),
        ("error-toast-closed", lambda: invoke(pid, "Dismiss"),
         lambda rows: not named(rows, "Error from the tour")),
        ("info-toast", lambda: invoke(pid, "Show info toast"),
         lambda rows: named(rows, "Information from the tour")),
    ):
        try:
            action()
            rows, _ = observe(pid, phase, ready)
            check("linux", phase, rows)
        except (ObservationError, NotImplementedError, GLib.Error) as error:
            failures.append(f"{phase}: {error}")
    if failures:
        raise ObservationError(" ".join(failures))


def set_value(pid):
    text_editable(pid, phase='set-value')


def copied_value(expected, seconds=5):
    """Wait for the asynchronous copy request; retry reads, never change the selection."""
    deadline = time.monotonic() + seconds
    observed = 'clipboard not available'
    while time.monotonic() < deadline:
        try:
            output = subprocess.run(['xclip', '-selection', 'clipboard', '-o'],
                                    check=True, capture_output=True, text=True, timeout=1).stdout
            if output == expected:
                return output
            observed = 'clipboard value differs'
        except subprocess.CalledProcessError as error:
            observed = str(error.stderr or error)
        except subprocess.TimeoutExpired:
            observed = 'clipboard read timed out'
        time.sleep(.1)
    raise ObservationError('Application value differs or clipboard unavailable after copy: ' + observed)


def text_editable(pid, phase='text-editable'):
    rows, elements = observe(pid, phase, lambda rows: named(rows, 'Name', 'edit'))
    field = named(rows, 'Name', 'edit')
    if not field:
        raise ObservationError('Name input absent')
    element = elements[field['id']]
    interfaces = {name.rsplit('.', 1)[-1] for name in element.get_interfaces()}
    if 'Text' not in interfaces:
        raise ObservationError('Name must expose Text')
    editable = element.queryEditableText() if 'EditableText' in interfaces else None
    if editable is None:
        print(f'Known issue YARD#83: AT-SPI Name exposes no EditableText; '
              f'SetTextContents and InsertText cannot be checked. Required Text checks continue [{phase}].', flush=True)
    if not element.queryComponent().grabFocus():
        raise ObservationError('Cannot focus Name')
    expected = SAMPLE if phase == 'set-value' else 'yard'
    if phase == 'set-value' and editable is not None:
        if not editable.setTextContents(expected):
            raise ObservationError('AT-SPI EditableText.setTextContents returned false.')
        key('End')
    else:
        key('ctrl+a')
        subprocess.run(['xdotool', 'type', '--clearmodifiers', expected], check=True, timeout=5)
    text = element.queryText()

    def wait_for(predicate, message):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            element.clearCache()
            if predicate():
                return
            time.sleep(.15)
        raise ObservationError(message)

    wait_for(lambda: text.getText(0, -1) == expected and text.caretOffset == len(expected),
             'GetText/GetCaretOffset did not match typing')
    result = dict(interfaces=sorted(interfaces), typed_text=text.getText(0, -1),
                  typed_caret=text.caretOffset,
                  editable_text_available=editable is not None,
                  set_value_verified=phase == 'set-value' and editable is not None,
                  insertion_verified=False,
                  unavailable_operations=[] if editable is not None else ['SetTextContents', 'InsertText'],
                  known_defects=[] if editable is not None else ['YARD#83'])
    # SetSelection changes an existing keyboard-created selection.
    key('shift+Left')
    key('shift+Left')
    wait_for(lambda: text.getNSelections() == 1, 'Keyboard selection absent')
    if not text.setSelection(0, 1, 3):
        raise ObservationError('SetSelection returned false')
    wait_for(lambda: tuple(text.getSelection(0)) == (1, 3) and text.caretOffset == 3,
             'GetSelection/GetCaretOffset did not round-trip')
    result.update(selection=list(text.getSelection(0)), selection_caret=text.caretOffset)
    if phase == 'text-editable' and editable is not None:
        try:
            inserted = editable.insertText(3, 'X', 1)
        except GLib.Error as error:
            if str(error) != 'atspi_error: editing operation is not supported (1)':
                raise
            element.clearCache()
            if text.getText(0, -1) != expected:
                raise ObservationError('Unsupported InsertText changed the text')
            print('Known issue YARD#83: EditableText.InsertText is unsupported. '
                  'AT-SPI text stayed unchanged [text-editable].', flush=True)
            result.update(unavailable_operations=['InsertText'], known_defects=['YARD#83'])
        else:
            if not inserted:
                raise ObservationError('InsertText returned false')
            expected = 'yarXd'
            wait_for(lambda: text.getText(0, -1) == expected, 'InsertText result differs')
            result.update(inserted_text=text.getText(0, -1), insertion_verified=True)
    result['final_text'] = expected
    # The keyboard copy path reads the application model, independently of AT-SPI.
    key('ctrl+a')
    key('ctrl+c')
    copied = copied_value(expected)
    if copied != expected:
        raise ObservationError('Application value differs from AT-SPI text')
    result['application_value'] = copied
    Path(f'{phase}-result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(f'OS observation [{phase}] Required Text GetText, caret, SetSelection, GetSelection and application copy matched; '
          f'EditableText write verified={result["set_value_verified"]}, '
          f'InsertText verified={result["insertion_verified"]}.', flush=True)


def main(pid, case):
    # The frame enables org.a11y.Status on this session before launching YARD.
    if pyatspi.Registry.getDesktop(0) is None:
        print("The runner has no AT-SPI desktop.", file=sys.stderr)
        return 77
    if case == "tree":
        rows, _ = observe(pid, case, lambda rows: named(rows, "Dump tree"))
        check("linux", case, rows)
    elif case == "dialog-and-alerts":
        dialogs_and_alerts(pid)
    elif case == "set-value":
        set_value(pid)
    elif case == 'text-editable':
        text_editable(pid)
    elif case == "palette":
        key("ctrl+shift+p")
        rows, _ = observe(pid, case, lambda rows: named(rows, "Command", "edit"))
        check("linux", case, rows)
    elif case == 'palette-scroll':
        palette_scroll(pid)
    elif case == "dump-and-errors":
        rows, _ = observe(pid, "before-dump", lambda rows: named(rows, "Dump tree"))
        button = named(rows, "Dump tree", "button")
        if not button:
            raise ObservationError("AT-SPI has no push button named 'Dump tree'.")
        print(f"OS observation [before-dump] {describe(rows[0])}, {describe(button)}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(int(sys.argv[1]), sys.argv[2]))
    except (ObservationError, NotImplementedError, GLib.Error) as error:
        raise SystemExit(str(error)) from None
