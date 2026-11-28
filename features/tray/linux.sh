#!/usr/bin/env bash
# shellcheck disable=SC2154,SC2329

before_feature_build() {
    feature_build_script="$feature_root/tray/build.py"
}

tray_capture() {
    local image=$1
    shift
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image.png" &&
        "$python" "$feature_root/tray/checks.py" tesseract "$case_dir/$image.png" "$@"
}

tray_click() {
    local step=$1 label=$2 point x y
    point=$(wait_until 10 tray_capture "$step-button" button "$label")
    read -r x y <<< "$point"
    timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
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

tray_no_watcher() {
    local owner
    owner=$(timeout 4s gdbus call --session --dest org.freedesktop.DBus \
        --object-path /org/freedesktop/DBus --method org.freedesktop.DBus.NameHasOwner \
        org.kde.StatusNotifierWatcher)
    if [[ $owner != '(false,)' ]]; then
        printf 'Expected no StatusNotifierWatcher on the xfwm4 session bus; NameHasOwner returned %s.\n' "$owner" >&2
        return 77
    fi
    printf 'org.kde.StatusNotifierWatcher has no owner.\n'
}

tray_watcher_case() {
    if ! "$python" -c 'from gi.repository import Gio, GLib' 2>&1; then
        printf 'The watcher fixture requires Gio from the runner package python3-gi.\n' >&2
        return 77
    fi
    "$python" -u "$feature_root/tray/watcher.py" watch > "$case_dir/dbus.log" 2>&1 &
    other_pid=$!
    if ! wait_until 10 tray_dbus empty; then
        printf 'The StatusNotifierWatcher fixture could not start. See dbus.log.\n' >&2
        tail -n 8 dbus.log >&2
        return 77
    fi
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
            tray_trace tray-set --level WARN --message 'tray setup failed' \
                --event-field 'reason=no tray on this desktop'
            tray_status unavailable 'Unavailable · no tray on this desktop'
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
    case_body "$1"
}

prepare_case() {
    case "$case_name" in
        privacy-and-errors) ;;
        watcher) run_case "$case_name" tray_watcher_case tray_isolated ;;
        *) run_case "$case_name" tray_case ;;
    esac
}
