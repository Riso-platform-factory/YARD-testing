# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

before_feature_build() {
    feature_build_script="$feature_root/autostart/build.py"
}

autostart_check() {
    "$python" "$feature_root/autostart/checks.py" "$@"
}

autostart_capture() {
    local image=$1
    shift
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image.png" &&
        autostart_check screen tesseract "$case_dir/$image.png" "$@"
}

autostart_status() {
    wait_until 10 autostart_capture "$1" status "$2"
    printf 'Card %s: %s\n' "$1" "$2"
}

autostart_start() {
    start_app
    executable=$(readlink -f "/proc/$app_pid/exe")
    printf '%s\n' "$executable" "$HOME" "$YARD_HOME" > privacy-paths.txt
    if [[ $case_name == path-mismatch ]]; then printf '%s\n' "$old_executable" >> privacy-paths.txt; fi
    trace autostart-status --field extension=autostart_tour --message checked --event-field "status=Disabled"
    wait_until 10 autostart_capture buttons card
    autostart_status initial Disabled
}

autostart_updated() {
    local enabled=$1 status=$2 minimum=$3
    trace autostart-set --field extension=autostart_tour --field "enabled=$enabled" \
        --message updated --event-field "status=$status" --minimum "$minimum"
}

autostart_click() {
    local step=$1 label=$2 point x y
    point=$(wait_until 10 autostart_capture "$step-button" button "$label")
    read -r x y <<< "$point"
    timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
    printf 'Clicked %s\n' "$label"
}

autostart_action() {
    local step=$1 label=$2 status=$3 enabled=$4 minimum=$5
    autostart_click "$step" "$label"
    autostart_updated "$enabled" "$status" "$minimum"
    autostart_status "$step" "$status"
}

autostart_exited() {
    ! kill -0 "$app_pid" 2>/dev/null
}

autostart_quit() {
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers ctrl+q
    trace app-quit --message quitting
    wait_until 15 autostart_exited
    wait "$app_pid"
    app_pid=''
    printf 'YARD exited successfully after Ctrl+Q.\n'
}

autostart_absent() {
    if [[ -e $entry || -L $entry ]]; then
        printf 'The autostart desktop entry still exists.\n' >&2
        return 1
    fi
    printf 'The autostart desktop entry is absent.\n'
}

autostart_cleanup() {
    cleanup_case
    if [[ -n $autostart_config ]]; then rm -rf -- "$autostart_config"; fi
}

autostart_case() {
    local identifier executable
    # The EXIT trap runs after this function returns.
    autostart_config=''
    trap autostart_cleanup EXIT
    autostart_config=$(mktemp -d "$RUNNER_TEMP/yard-autostart.XXXXXXXX")
    export XDG_CONFIG_HOME="$autostart_config"
    export "$tour_variable=1"
    identifier=$("$python" -c 'import json, sys; print(json.load(open(sys.argv[1]))["identifier"])' \
        "$RESULTS/autostart-product.json")
    entry="$XDG_CONFIG_HOME/autostart/$identifier.desktop"
    autostart_absent
    case "$case_name" in
        enable-disable)
            autostart_start
            autostart_absent
            autostart_action enable Enable Enabled True 1
            autostart_check desktop check "$entry" "$executable"
            cp -- "$entry" "$case_dir/enabled.desktop"
            autostart_action enable-again Enable Enabled True 2
            cmp -- "$case_dir/enabled.desktop" "$entry"
            printf 'Repeated enable kept the desktop entry byte for byte.\n'
            autostart_action disable Disable Disabled False 1
            autostart_absent
            autostart_action disable-again Disable Disabled False 2
            autostart_absent
            autostart_quit
            ;;
        hidden-and-malformed)
            autostart_check desktop fixture "$entry" "$(readlink -f "$CARGO_TARGET_DIR/debug/yard")"
            cp -- "$entry" "$case_dir/hidden.desktop"
            autostart_start
            autostart_action disable-hidden Disable Disabled False 1
            cmp -- "$case_dir/hidden.desktop" "$entry"
            printf 'Disabling kept the hidden desktop entry byte for byte.\n'
            autostart_quit

            : > "$entry"
            case_dir="$case_dir/restart"
            mkdir -p "$case_dir"
            cd "$case_dir"
            autostart_start
            autostart_action enable-malformed Enable Enabled True 1
            autostart_check desktop check "$entry" "$executable"
            cp -- "$entry" "$case_dir/replaced.desktop"
            autostart_quit
            ;;
        path-mismatch)
            local old_executable=/old/yard
            autostart_start
            autostart_action enable Enable Enabled True 1
            autostart_check desktop check "$entry" "$executable"
            sed "s|^Exec=.*|Exec=\"$old_executable\"|" "$entry" > "$case_dir/mismatch.desktop"
            cp -- "$case_dir/mismatch.desktop" "$entry"
            autostart_click refresh Refresh
            trace autostart-status --field extension=autostart_tour --message checked --event-field status=PathMismatch
            autostart_status refresh PathMismatch
            cmp -- "$case_dir/mismatch.desktop" "$entry"
            autostart_action repair Enable Enabled True 2
            autostart_check desktop check "$entry" "$executable"
            autostart_quit
            autostart_check desktop check "$entry" "$executable"
            ;;
        quit-cleanup)
            autostart_start
            autostart_action enable Enable Enabled True 1
            autostart_check desktop check "$entry" "$executable"
            autostart_quit
            autostart_absent
            autostart_updated False Disabled 1
            ;;
    esac
}

prepare_case() {
    if [[ $case_name != privacy-and-errors ]]; then run_case "$case_name" autostart_case; fi
}
