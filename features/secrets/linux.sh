# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

secrets_check() {
    "$python" "$feature_root/secrets/checks.py" "$@"
}

secrets_capture() {
    local image=$1
    shift
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image.png" &&
        secrets_check screen tesseract "$case_dir/$image.png" "$@"
}

secrets_trace() {
    trace secret --field extension=secrets_tour "$@"
}

secrets_ready() {
    start_app
    click "Start clean"
    if [[ $case_name == no-service ]]; then
        secrets_trace --field op=delete --level WARN --message 'secret store unavailable'
        wait_until 10 secrets_capture ready status 'Unavailable · secret store unavailable'
    else
        secrets_trace --field op=delete --message deleted
    fi
    wait_until 10 secrets_capture buttons card
}

secrets_action() {
    local step=$1 label=$2 result=$3 point x y
    shift 3
    point=$(wait_until 10 secrets_capture "$step-button" button "$label")
    read -r x y <<< "$point"
    timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
    secrets_trace "$@"
    wait_until 10 secrets_capture "$step-result" status "$result"
    printf '%s: clicked %s and observed %s\n' "$step" "$label" "$result"
}

secrets_store() {
    secrets_check store linux "$@"
}

secrets_quit() {
    wait_until 10 find_window
    timeout 5s xdotool windowactivate --sync "$yard_window"
    # Send the shortcut through the focused window using normal X input.
    timeout 5s xdotool key --clearmodifiers ctrl+q
    trace app-quit --message quitting --level DEBUG
    wait_until 15 secrets_exited
    wait "$app_pid"
    app_pid=''
    printf 'YARD exited successfully after Ctrl+Q.\n'
}

secrets_exited() {
    ! kill -0 "$app_pid" 2>/dev/null
}

secrets_keyring_ready() {
    local collection
    collection=$(timeout 3s gdbus call --session --dest org.freedesktop.secrets \
        --object-path /org/freedesktop/secrets --method org.freedesktop.Secret.Service.ReadAlias default) ||
        return 1
    [[ $collection =~ \'(/org/freedesktop/secrets/collection/[^\'[:space:]]+)\' ]] || return 1
    timeout 3s gdbus call --session --dest org.freedesktop.secrets \
        --object-path "${BASH_REMATCH[1]}" \
        --method org.freedesktop.DBus.Properties.Get org.freedesktop.Secret.Collection Locked |
        grep -F '(<false>,)'
}

secrets_start_keyring() {
    local -a activation_env=(XDG_DATA_HOME XDG_RUNTIME_DIR DISPLAY)
    export XDG_DATA_HOME="$keyring_dir/data" XDG_RUNTIME_DIR="$keyring_dir/runtime"
    mkdir -p "$XDG_DATA_HOME"
    mkdir -m 700 "$XDG_RUNTIME_DIR"
    unset GNOME_KEYRING_CONTROL
    # The isolated session inherits the frame's X11 environment. Pass it to activated services too.
    if [[ -n ${XAUTHORITY:-} ]]; then activation_env+=(XAUTHORITY); fi
    dbus-update-activation-environment "${activation_env[@]}"
    # A nonempty fixture password makes --unlock create the disposable login keyring.
    gnome-keyring-daemon --foreground --unlock --components=secrets \
        < <(printf '%s' 'yard-runner-fixture') >keyring.log 2>&1 &
    other_pid=$!
    if ! wait_until 10 secrets_keyring_ready >>keyring.log 2>&1; then
        printf 'An unlocked Secret Service with a default collection could not be started. See keyring.log.\n' >&2
        return 77
    fi
    printf 'An unlocked Secret Service is ready on the private session bus.\n'
}

secrets_isolated() (
    keyring_dir=$(mktemp -d "$RUNNER_TEMP/yard-secrets.XXXXXXXX")
    trap 'XDG_RUNTIME_DIR="$keyring_dir/runtime" cleanup_runtime "$keyring_dir"' EXIT
    case_body "$1" secrets_start_keyring
)

secrets_case() {
    local observed
    export "$tour_variable=1"
    if [[ $case_name == no-service ]]; then
        # An explicit nonexistent socket also prevents X11 D-Bus autolaunch.
        export DBUS_SESSION_BUS_ADDRESS="unix:path=$case_dir/no-session-bus"
    fi
    secrets_ready
    case "$case_name" in
        round-trip)
            secrets_action set Set Ok --field op=set --message stored
            secrets_store 1
            secrets_action get Get '16 bytes · first tour value' --field op=get --message read --event-field found=True
            secrets_action overwrite Overwrite Ok --field op=set --message stored --minimum 2
            secrets_store 1
            secrets_action get-replacement Get '22 bytes · replacement tour value' --field op=get --message read --event-field found=True --minimum 2
            secrets_action delete Delete Ok --field op=delete --message deleted --minimum 2
            secrets_store 0
            secrets_action get-missing Get 'no entry' --field op=get --message read --event-field found=False
            secrets_action delete-missing Delete Ok --field op=delete --message deleted --minimum 3
            ;;
        refusals)
            secrets_store 0
            secrets_action too-large 'Set 2561 bytes' 'TooLarge · secret too large' --field op=set --level INFO --message refused --event-field 'reason=secret too large'
            secrets_store 0
            secrets_action invalid-key 'Set invalid key' 'InvalidKey · invalid secret key' --field op=set --level INFO --message refused --event-field 'reason=invalid secret key'
            secrets_store 0
            ;;
        no-service)
            secrets_action unavailable Set 'Unavailable · secret store unavailable' --field op=set --level WARN --message 'secret store unavailable'
            grep -E 'WARN.*secret store unavailable' "$YARD_HOME/logs/yard.log"
            ;;
        cleanup)
            secrets_action set Set Ok --field op=set --message stored
            secrets_store 1
            secrets_quit
            observed=$(secrets_store 0 1)
            printf '%s\n' "$observed"
            if [[ $observed == *'count = 1' ]]; then
                case_dir="$case_dir/restart"
                mkdir -p "$case_dir"
                cd "$case_dir"
                secrets_ready
                secrets_store 0
                secrets_quit
                printf 'Cleanup completed at the next start.\n'
            else
                printf 'Cleanup completed at normal quit.\n'
            fi
            return
            ;;
    esac
    secrets_quit
    if [[ $case_name == no-service ]] && grep -qi 'panicked at' stderr.log; then
        printf 'YARD reported a panic in stderr.log.\n' >&2
        return 1
    fi
}

prepare_case() {
    case "$case_name" in
        privacy) ;;
        no-service) run_case "$case_name" secrets_case ;;
        *) run_case "$case_name" secrets_case secrets_isolated ;;
    esac
}
