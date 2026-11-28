"""A private StatusNotifierWatcher and D-Bus client for the Linux tray case."""

import argparse

from gi.repository import Gio, GLib

WATCHER = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"
ITEM = "org.kde.StatusNotifierItem"
MENU = "com.canonical.dbusmenu"
DBUS = "org.freedesktop.DBus"
DBUS_PATH = "/org/freedesktop/DBus"
PROPERTIES = "org.freedesktop.DBus.Properties"
INTERFACE = Gio.DBusNodeInfo.new_for_xml(f"""<node><interface name="{WATCHER}">
  <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
  <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
  <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
  <property name="ProtocolVersion" type="i" access="read"/>
  <signal name="StatusNotifierItemRegistered"><arg type="s"/></signal>
  <signal name="StatusNotifierItemUnregistered"><arg type="s"/></signal>
</interface></node>""")


def call(bus, name, path, interface, member, signature=None, args=()):
    parameters = GLib.Variant(signature, args) if signature else None
    return bus.call_sync(name, path, interface, member, parameters, None,
                         Gio.DBusCallFlags.NO_AUTO_START, 2500, None).unpack()


def watch(bus):
    registrations = {}

    def notify(connection, member, item):
        connection.emit_signal(None, WATCHER_PATH, WATCHER, member, GLib.Variant("(s)", (item,)))
        connection.emit_signal(None, WATCHER_PATH, PROPERTIES, "PropertiesChanged",
                               GLib.Variant("(sa{sv}as)", (WATCHER, {
                                   "RegisteredStatusNotifierItems": GLib.Variant("as", list(registrations)),
                               }, [])))
        print(f"{member}: {item}", flush=True)

    def method(connection, sender, _path, _interface, _member, parameters, invocation):
        service, = parameters.unpack()
        name, path = (sender, service) if service.startswith("/") else (service, "/StatusNotifierItem")
        address = name + path
        is_new = address not in registrations
        registrations[address] = name
        invocation.return_value(GLib.Variant("()", ()))
        if is_new:
            notify(connection, "StatusNotifierItemRegistered", address)

    def property_value(_connection, _sender, _path, _interface, prop):
        return {
            "RegisteredStatusNotifierItems": GLib.Variant("as", list(registrations)),
            "IsStatusNotifierHostRegistered": GLib.Variant("b", True),
            "ProtocolVersion": GLib.Variant("i", 0),
        }[prop]

    def owner_changed(connection, _sender, _path, _interface, _signal, parameters, *_):
        name, old, new = parameters.unpack()
        if old and old != new:
            for address, owner in list(registrations.items()):
                if owner == name:
                    del registrations[address]
                    notify(connection, "StatusNotifierItemUnregistered", address)

    bus.register_object(WATCHER_PATH, INTERFACE.interfaces[0], method, property_value, None)
    bus.signal_subscribe(DBUS, DBUS, "NameOwnerChanged", DBUS_PATH, None,
                         Gio.DBusSignalFlags.NONE, owner_changed)
    result, = call(bus, DBUS, DBUS_PATH, DBUS, "RequestName", "(su)", (WATCHER, 4))
    if result != 1:
        raise SystemExit(f"Could not own {WATCHER}; RequestName returned {result}")
    print(f"Ready: {WATCHER}", flush=True)
    GLib.MainLoop().run()


def property_get(bus, name, path, interface, prop):
    value, = call(bus, name, path, PROPERTIES, "Get", "(ss)", (interface, prop))
    return value


def check(bus, command):
    items = property_get(bus, WATCHER, WATCHER_PATH, WATCHER, "RegisteredStatusNotifierItems")
    if command == "empty":
        if items:
            raise SystemExit(f"Expected no StatusNotifierItems, found {items!r}")
        print("The watcher has no registered StatusNotifierItems.")
        return
    if len(items) != 1:
        raise SystemExit(f"Expected one StatusNotifierItem, found {items!r}")
    name, path = items[0].split("/", 1)
    path = "/" + path
    if command == "activate":
        call(bus, name, path, ITEM, "Activate", "(ii)", (0, 0))
        print(f"Sent {ITEM}.Activate to {items[0]}.")
        return
    tooltip = property_get(bus, name, path, ITEM, "ToolTip")
    if tooltip[2] != "YARD tray tour":
        raise SystemExit(f"Unexpected tooltip title {tooltip[2]!r}")
    menu_path = property_get(bus, name, path, ITEM, "Menu")
    _, (_, _, layout) = call(bus, name, menu_path, MENU, "GetLayout", "(iias)", (0, -1, []))
    visible = [entry for entry in layout if entry[1].get("visible", True)]
    labels = ["separator" if props.get("type") == "separator" else props.get("label")
              for _, props, _ in visible]
    if labels != ["Say hello", "separator", "More", "New Window", "Quit"]:
        raise SystemExit(f"Unexpected dbusmenu labels: {labels!r}")
    inner = [props.get("label") for _, props, _ in visible[2][2] if props.get("visible", True)]
    if inner != ["Inner"]:
        raise SystemExit(f"Unexpected More submenu labels: {inner!r}")
    if command == "hello":
        item_id = visible[0][0]
        call(bus, name, menu_path, MENU, "Event", "(isvu)",
             (item_id, "clicked", GLib.Variant("i", 0), 0))
        print(f"Sent {MENU}.Event clicked for Say hello (item {item_id}).")
    else:
        print(f"Observed {items[0]}, tooltip {tooltip[2]!r}, menu {labels!r}, submenu {inner!r}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["watch", "empty", "inspect", "hello", "activate"])
    args = parser.parse_args()
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        if args.command == "watch":
            watch(bus)
        else:
            check(bus, args.command)
    except GLib.Error as error:
        raise SystemExit(str(error)) from error
