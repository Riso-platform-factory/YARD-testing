"""Inspect the tour on the runner's active AT-SPI bus."""

import json
from pathlib import Path
import subprocess
import sys
import time

from checks import ObservationError, ROLES, SAMPLE, check, describe

try:
    import pyatspi
    from gi.repository import GLib
except ImportError as error:
    print(f"AT-SPI runner dependency unavailable: {error}", file=sys.stderr)
    raise SystemExit(77) from None


def walk(node, parent, rows, elements):
    if node is None:
        return
    node.clearCache()
    role = node.getRoleName()
    state = node.getState()
    row = {
        "id": len(rows),
        "parent": parent,
        "name": node.name or "",
        "role": role,
        "selected": state.contains(pyatspi.STATE_SELECTED),
        "focused": state.contains(pyatspi.STATE_FOCUSED),
    }
    if role in ROLES["linux"]["tab"]:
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


def dialogs_and_alerts(pid):
    failures = []
    for phase, action, ready in (
        ("about", lambda: invoke(pid, "Open About"), lambda rows: named(rows, "About", "dialog")),
        ("about-closed", lambda: key("Escape"), lambda rows: not named(rows, "About", "dialog")),
        ("error-toast", lambda: invoke(pid, "Show error toast"),
         lambda rows: named(rows, "Error from the tour")),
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
    rows, elements = observe(pid, "set-value", lambda rows: named(rows, "Name", "edit"))
    field = named(rows, "Name", "edit")
    if not field:
        raise ObservationError("AT-SPI has no edit control named 'Name'.")
    element = elements[field["id"]]
    interfaces = element.get_interfaces()
    print(f"OS observation [set-value] {describe(field)} interfaces={', '.join(interfaces)}", flush=True)
    try:
        editable = element.queryEditableText()
    except NotImplementedError:
        # org.a11y.atspi.Value uses doubles and cannot carry a text string.
        raise ObservationError(
            "YARD#25: AT-SPI Name exposes no EditableText interface for setting a string."
        ) from None
    if not editable.setTextContents(SAMPLE):
        raise ObservationError("AT-SPI EditableText.setTextContents returned false.")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        element.clearCache()
        if element.queryText().getText(0, -1) == SAMPLE:
            print("OS observation [set-value] EditableText write and Text readback matched the fixture.", flush=True)
            return
        time.sleep(0.15)
    raise ObservationError("AT-SPI Text did not read back the string after EditableText.setTextContents.")


def text_editable(pid):
    rows, elements = observe(pid, 'text-editable', lambda rows: named(rows, 'Name', 'edit'))
    field = named(rows, 'Name', 'edit')
    if not field:
        raise ObservationError('Name input absent')
    element = elements[field['id']]
    interfaces = {name.rsplit('.', 1)[-1] for name in element.get_interfaces()}
    if not {'Text', 'EditableText'} <= interfaces:
        raise ObservationError('Name must expose Text and EditableText')
    if not element.queryComponent().grabFocus():
        raise ObservationError('Cannot focus Name')
    key('ctrl+a')
    subprocess.run(['xdotool', 'type', '--clearmodifiers', 'yard'], check=True, timeout=5)
    text, editable = element.queryText(), element.queryEditableText()

    def wait_for(predicate, message):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            element.clearCache()
            if predicate():
                return
            time.sleep(.15)
        raise ObservationError(message)

    wait_for(lambda: text.getText(0, -1) == 'yard' and text.caretOffset == 4,
             'GetText/GetCaretOffset did not match typing')
    result = dict(interfaces=sorted(interfaces), typed_text=text.getText(0, -1),
                  typed_caret=text.caretOffset)
    # SetSelection changes an existing keyboard-created selection.
    key('shift+Left')
    key('shift+Left')
    wait_for(lambda: text.nSelections == 1, 'Keyboard selection absent')
    if not text.setSelection(0, 1, 3):
        raise ObservationError('SetSelection returned false')
    wait_for(lambda: tuple(text.getSelection(0)) == (1, 3) and text.caretOffset == 3,
             'GetSelection/GetCaretOffset did not round-trip')
    result.update(selection=list(text.getSelection(0)), selection_caret=text.caretOffset)
    if not editable.insertText(3, 'X', 1):
        raise ObservationError('InsertText returned false')
    wait_for(lambda: text.getText(0, -1) == 'yarXd', 'InsertText result differs')
    result['inserted_text'] = text.getText(0, -1)
    # The keyboard copy path reads the application model, independently of AT-SPI.
    key('ctrl+a')
    key('ctrl+c')
    copied = subprocess.run(['xclip', '-selection', 'clipboard', '-o'], check=True,
                            capture_output=True, text=True, timeout=5).stdout
    if copied != 'yarXd':
        raise ObservationError('Application value differs from AT-SPI text')
    result['application_value'] = copied
    Path('text-editable-result.json').write_text(json.dumps(result, indent=2) + '\n')
    print('OS observation [text-editable] Text, EditableText, caret, selection, insertion and application copy matched.', flush=True)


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
