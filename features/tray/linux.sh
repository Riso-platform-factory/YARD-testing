#!/usr/bin/env bash
# shellcheck disable=SC2154,SC2329

tray_read() {
    local image=$1
    shift
    local tree="$case_dir/$image-atspi.json"
    timeout 10s "$python" "$feature_root/tray/linux-atspi.py" --pid "$app_pid" --output "$tree" &&
        "$python" "$feature_root/tray/checks.py" tree "$tree" "$@"
}

tray_capture() {
    local image=$1
    shift
    tray_read "$image" "$@" || return
    timeout 8s import -window "$yard_window" "$case_dir/$image.png" || true
}

tray_click() {
    local step=$1 label=$2 point x y
    point=$(wait_until 10 tray_read "$step-button" button "$label")
    read -r x y <<< "$point"
    timeout 8s import -window "$yard_window" "$case_dir/$step-button.png" || true
    timeout 5s xdotool mousemove "$x" "$y" click 1
    printf 'Clicked %s\n' "$label"
}

tray_status() {
    local image=$1 expected=$2
    wait_until 10 tray_capture "$image" status "$expected"
    printf 'Card %s: %s\n' "$image" "$expected"
}

tray_trace() {
    local group=$1
    shift
    trace "$group" --field extension=tray_tour "$@"
}

tray_dbus() {
    timeout 8s "$python" "$feature_root/tray/watcher.py" "$@"
}

tray_no_set_warn() {
    "$python" - "$scripts" "${case_home:-$case_dir/home}/logs" <<'PY'
import json
import sys

sys.path.insert(0, sys.argv[1])
from logs import iter_lifecycle_lines

groups = {}
warns = []
for raw in iter_lifecycle_lines(sys.argv[2]):
    try:
        row = json.loads(raw)
    except json.JSONDecodeError:
        continue
    if row.get("kind") == "group-start":
        groups[row["id"]] = row
    elif row.get("kind") == "line" and row.get("level") == "WARN":
        group = groups.get(row.get("group"), {})
        if group.get("name") == "tray-set" and (group.get("fields") or {}).get("extension") == "tray_tour":
            warns.append(row.get("message", ""))
if warns:
    raise SystemExit(f"Unexpected WARN in tray-set: {warns!r}")
print("Verified no WARN in tray-set.")
PY
}

tray_watcher_owned() {
    local owner
    owner=$(timeout 4s gdbus call --session --dest org.freedesktop.DBus \
        --object-path /org/freedesktop/DBus --method org.freedesktop.DBus.NameHasOwner \
        org.kde.StatusNotifierWatcher)
    [[ $owner == '(true,)' ]]
}

tray_watcher_absent() {
    local owner
    owner=$(timeout 4s gdbus call --session --dest org.freedesktop.DBus \
        --object-path /org/freedesktop/DBus --method org.freedesktop.DBus.NameHasOwner \
        org.kde.StatusNotifierWatcher)
    [[ $owner == '(false,)' ]]
}

tray_no_watcher() {
    local owner bus_label=${1:-xfwm4}
    owner=$(timeout 4s gdbus call --session --dest org.freedesktop.DBus \
        --object-path /org/freedesktop/DBus --method org.freedesktop.DBus.NameHasOwner \
        org.kde.StatusNotifierWatcher)
    if [[ $owner != '(false,)' ]]; then
        printf 'Expected no StatusNotifierWatcher on the %s session bus; NameHasOwner returned %s.\n' "$bus_label" "$owner" >&2
        return 77
    fi
    printf 'org.kde.StatusNotifierWatcher has no owner.\n'
}

tray_require_gi() {
    if ! "$python" -c 'from gi.repository import Gio, GLib' 2>&1; then
        printf 'The watcher fixture requires Gio from the runner package python3-gi.\n' >&2
        return 77
    fi
}

tray_start_watcher() {
    local log_file=${1:-dbus.log}
    "$python" -u "$feature_root/tray/watcher.py" watch > "$case_dir/$log_file" 2>&1 &
    other_pid=$!
    if ! wait_until 10 tray_watcher_owned; then
        printf 'The StatusNotifierWatcher fixture could not start. See %s.\n' "$log_file" >&2
        tail -n 8 "$case_dir/$log_file" >&2
        return 77
    fi
}

tray_stop_watcher() {
    stop_process "$other_pid"
    other_pid=''
    wait_until 10 tray_watcher_absent
    printf 'Stopped StatusNotifierWatcher fixture.\n'
}

tray_watcher_case() {
    tray_require_gi
    tray_start_watcher dbus.log
    if ! wait_until 10 tray_dbus empty; then
        printf 'The StatusNotifierWatcher fixture could not start. See dbus.log.\n' >&2
        tail -n 8 dbus.log >&2
        return 77
    fi
    tray_case
}

tray_late_watcher_case() {
    tray_require_gi
    tray_no_watcher isolated
    tray_case
}

tray_exited() {
    ! kill -0 "$app_pid" 2>/dev/null
}

tray_quit() {
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers ctrl+q
    trace app-quit --message quitting
    wait_until 15 tray_exited
    wait "$app_pid"
    app_pid=''
    printf 'YARD exited successfully after Ctrl+Q.\n'
}

tray_case() {
    export "$tour_variable=1"
    if [[ $case_name == no-watcher ]]; then tray_no_watcher; fi
    start_app
    wait_until 10 tray_capture buttons card
    case "$case_name" in
        no-watcher)
            tray_click show 'Show tray'
            tray_trace tray-set --message shown
            tray_status waiting 'Waiting for a tray'
            trace app-running --level WARN --message 'no tray on this desktop yet' \
                --event-field extension=tray_tour
            tray_no_set_warn
            ;;
        watcher)
            tray_status counters-start 'Say hello: 0 · Inner: 0 · Activations: 0'
            tray_click show 'Show tray'
            tray_trace tray-set --message shown
            tray_status shown 'Tray shown'
            wait_until 10 tray_dbus inspect
            tray_dbus hello
            tray_trace tray-menu-action --field action=tray_tour::SayHello --message dispatched \
                --event-field target=window
            tray_status hello 'Say hello: 1 · Inner: 0 · Activations: 0'
            tray_dbus activate
            tray_trace tray-activate --message handled
            tray_status activated 'Say hello: 1 · Inner: 0 · Activations: 1'
            tray_click remove 'Remove tray'
            tray_trace tray-remove --message removed
            tray_status removed 'Tray removed'
            wait_until 10 tray_dbus empty
            ;;
        late-watcher)
            tray_status counters-start 'Say hello: 0 · Inner: 0 · Activations: 0'
            tray_click show 'Show tray'
            tray_trace tray-set --message shown
            tray_no_set_warn
            tray_status waiting 'Waiting for a tray'
            trace app-running --level WARN --message 'no tray on this desktop yet' \
                --event-field extension=tray_tour
            tray_start_watcher dbus.log
            tray_trace tray-status --field status=Shown --message handled
            tray_status shown 'Tray shown'
            wait_until 10 tray_dbus inspect
            tray_dbus hello
            tray_trace tray-menu-action --field action=tray_tour::SayHello --message dispatched \
                --event-field target=window
            tray_status hello 'Say hello: 1 · Inner: 0 · Activations: 0'
            tray_stop_watcher
            tray_trace tray-status --field status=Waiting --message handled
            tray_status waiting-again 'Waiting for a tray'
            tray_start_watcher dbus-restart.log
            tray_trace tray-status --field status=Shown --message handled --minimum 2
            tray_status shown-again 'Tray shown'
            wait_until 10 tray_dbus inspect
            ;;
        refusals)
            tray_click invalid 'Invalid icon'
            tray_trace tray-set --level INFO --message refused \
                --event-field 'reason=tray icon is not a valid PNG'
            tray_status invalid 'InvalidIcon · tray icon is not a valid PNG'
            ;;
    esac
    tray_quit
    if grep -Ei 'panicked at|fatal runtime error' stderr.log; then
        return 1
    fi
}

tray_isolated() {
    # Isolate XDG_RUNTIME_DIR so this session's at-spi-bus-launcher cannot
    # replace and unlink the main session's $XDG_RUNTIME_DIR/at-spi/bus_99.
    isolated_dir=$(mktemp -d "$RUNNER_TEMP/yard-isolated-tray.XXXXXXXX")
    export XDG_RUNTIME_DIR="$isolated_dir/runtime"
    trap 'cleanup_runtime "$isolated_dir"' EXIT
    mkdir -m 700 "$XDG_RUNTIME_DIR"
    dbus-update-activation-environment DISPLAY XDG_RUNTIME_DIR
    configure_accessibility >/dev/null
    case_body "$1"
}

prepare_case() {
    case "$case_name" in
        privacy-and-errors) ;;
        watcher) run_case "$case_name" tray_watcher_case tray_isolated ;;
        late-watcher) run_case "$case_name" tray_late_watcher_case tray_isolated ;;
        *) run_case "$case_name" tray_case ;;
    esac
}
