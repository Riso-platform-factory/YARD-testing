# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
toggle_check() {
    "$python" "$feature_root/extension-toggle/checks.py" "$@"
}

toggle_capture() {
    local name=$1
    shift
    local image="$case_dir/$name.png"
    timeout 8s import -window "$yard_window" -resize 200% "$image" &&
        toggle_check screen tesseract "$image" "$@"
}

toggle_screen() {
    wait_until 8 toggle_capture "$@" >/dev/null
}

toggle_key() {
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers "$1"
    printf 'Sent %s to YARD window %s\n' "$1" "$yard_window"
}

toggle_drag() {
    local points from_x from_y to_x to_y i
    if ! points=$(wait_until 8 toggle_capture drag-targets 'Toggle note' 'Drop note here'); then
        printf 'Cannot locate both drag endpoints on the X11 screenshot.\n' >&2
        return 77
    fi
    read -r from_x from_y to_x to_y <<< "$points"
    if ! timeout 5s xdotool mousemove --window "$yard_window" "$from_x" "$from_y" sleep 0.15 mousedown 1; then
        timeout 3s xdotool mouseup 1 || true
        printf 'X11 could not start the drag with xdotool.\n' >&2
        return 77
    fi
    for ((i = 1; i <= 12; i++)); do
        if ! timeout 3s xdotool mousemove --window "$yard_window" \
            "$((from_x + (to_x - from_x) * i / 12))" "$((from_y + (to_y - from_y) * i / 12))"; then
            timeout 3s xdotool mouseup 1 || true
            printf 'X11 refused pointer movement during the drag.\n' >&2
            return 77
        fi
        sleep 0.07
    done
    if ! timeout 3s xdotool sleep 0.2 mouseup 1; then
        printf 'X11 could not release the pointer button at the drop target.\n' >&2
        return 77
    fi
    printf 'Dragged note from (%s, %s) to (%s, %s) via X11\n' "$from_x" "$from_y" "$to_x" "$to_y"
}

toggle_process_exited() {
    ! kill -0 "$app_pid" 2>/dev/null
}

toggle_case() {
    local home=${case_home:-$case_dir/home} setting=on points x y
    local url='yard://toggle_tour/hello'
    case "$case_name" in
        layout-run2-off|url-off) setting=off ;;
        unknown-name|invalid-value|palette-off) setting=$case_name ;;
    esac
    # Leave the first run of each fresh tour with the default on state.
    if [[ $setting != on || $case_name == layout-run3-on ]]; then
        toggle_check settings "$home" "$setting"
    fi
    export "$tour_variable=on"
    start_app

    case "$case_name" in
        layout-run1)
            toggle_screen initial 'Toggle note' 'Hide aside' 'Extension toggle'
            toggle_key ctrl+alt+c
            trace toggle-tour-count --message counted --event-field count=1
            toggle_drag
            trace layout-op --field op=move --field node=toggle-note
            toggle_screen moved 'Extension toggle' 'Toggle note' '!Drop note here'
            ;;
        layout-run2-off)
            toggle_screen off 'Toggle note' 'Hide aside' '!Extension toggle'
            toggle_key ctrl+alt+c
            points=$(wait_until 8 toggle_capture hide-target 'Hide aside')
            read -r x y <<< "$points"
            timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
            toggle_screen hidden 'Toggle note' '!Hide aside' '!Extension toggle'
            ;;
        layout-run3-on)
            toggle_screen restored 'Extension toggle' 'Toggle note' '!Hide aside' '!Drop note here'
            ;;
        unknown-name|invalid-value)
            toggle_screen loaded 'Extension toggle' 'Toggle note' 'Hide aside'
            ;;
        change-while-running)
            toggle_screen initial 'Extension toggle' 'Toggle note'
            toggle_check settings "$home" off
            trace extensions-setting-changed --message 'applies at the next start' --level INFO
            toggle_screen still-on 'Extension toggle' 'Toggle note'
            toggle_key ctrl+alt+c
            trace toggle-tour-count --message counted --event-field count=1
            toggle_check settings "$home" explicit-on
            trace settings-reload --minimum 2
            toggle_screen after-no-effective-change 'Extension toggle' 'Toggle note'
            ;;
        palette-off)
            toggle_screen before-shortcut 'Extension toggle' 'Toggle note'
            toggle_key ctrl+shift+p
            sleep 1
            toggle_screen after-shortcut 'Extension toggle' 'Toggle note' '!Execute a command'
            ;;
        url-on|url-off)
            if [[ $case_name == url-on ]]; then
                toggle_screen before-url 'Extension toggle' 'last URL: none'
            else
                toggle_screen before-url 'Toggle note' 'Hide aside' '!Extension toggle'
            fi
            (cd "$source_dir" && timeout 15s "$CARGO_TARGET_DIR/debug/yard" dev "$url") \
                >second-stdout.log 2>second-stderr.log
            trace instance-request --message received --event-field urls=1
            if [[ $case_name == url-on ]]; then
                toggle_screen after-url 'Extension toggle' "$url"
            else
                trace url-open --message refused --level INFO --event-field 'reason=no such extension'
                toggle_screen after-url 'Toggle note' 'Hide aside' '!Extension toggle'
            fi
            ;;
    esac

    toggle_key ctrl+q
    wait_until 15 toggle_process_exited
    wait "$app_pid"
    app_pid=''
    toggle_check verify "$home" "$case_name"
}

prepare_case() {
    local case_home='' previous=''
    case "$case_name" in
        layout-run2-off) previous=layout-run1 ;;
        layout-run3-on) previous=layout-run2-off ;;
    esac
    if [[ -n $previous ]] && ! grep -qx PASS "$RESULTS/$previous/result.txt"; then
        block_case "$case_name" "The same-home prerequisite $previous did not pass. See its evidence."
        return
    fi
    if [[ $case_name == layout-run* ]]; then
        case_home="$RESULTS/extension-toggle-layout/home"
    fi
    run_case "$case_name" toggle_case
    if [[ -n $case_home ]] && ! toggle_check archive "$case_home" "$RESULTS/$case_name/home"; then
        printf 'FAIL\nCould not archive the run-specific logs and saved files.\n' > "$RESULTS/$case_name/result.txt"
    fi
}
