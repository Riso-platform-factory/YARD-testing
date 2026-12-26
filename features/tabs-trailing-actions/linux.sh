# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

tab_actions_exited() { ! kill -0 "$1" 2>/dev/null; }

tab_actions_atspi() {
    timeout 25s "$python" "$feature_root/tabs-trailing-actions/linux-atspi.py" "$@"
}

tab_actions_seed() {
    "$python" "$feature_root/i18n/checks.py" seed "$1" "$2"
}

tab_actions_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window" || true
    timeout 5s xdotool key --clearmodifiers ctrl+shift+w
    wait_until 15 tab_actions_exited "$app_pid"
    wait "$app_pid" || true
    app_pid=''
}

tab_actions_case() {
    local home="$case_dir/home"
    local slug="${case_name#tab-actions-}"
    tab_actions_seed "$home" en
    local tour=tab-actions
    if [[ $slug == zoom ]]; then tour=zoom; fi
    export "$tour_variable=$tour"
    start_app
    unset "$tour_variable"

    case "$case_name" in
        tab-actions-zoom)
            tab_actions_atspi zoom-card "$app_pid" "$case_dir"
            ;;
        tab-actions-layout)
            tab_actions_atspi observe "$app_pid" "$case_dir" layout
            ;;
        tab-actions-count)
            tab_actions_atspi observe "$app_pid" "$case_dir" layout before-count
            tab_actions_atspi click-button "$app_pid" Count
            tab_actions_atspi observe "$app_pid" "$case_dir" count-1
            tab_actions_atspi click-button "$app_pid" Count
            tab_actions_atspi observe "$app_pid" "$case_dir" count-2
            ;;
        tab-actions-popup)
            tab_actions_atspi observe "$app_pid" "$case_dir" layout before-popup
            tab_actions_atspi click-button "$app_pid" Options
            tab_actions_atspi observe "$app_pid" "$case_dir" popup-open
            tab_actions_atspi popup-pixels \
                "$case_dir/before-popup.png" \
                "$case_dir/popup-open.png" \
                "$case_dir/popup-open-atspi.json"
            tab_actions_atspi click-button "$app_pid" 'Hide Count'
            tab_actions_atspi observe "$app_pid" "$case_dir" popup-hidden
            tab_actions_atspi key "$app_pid" Escape
            tab_actions_atspi observe "$app_pid" "$case_dir" popup-closed
            ;;
        tab-actions-keys)
            tab_actions_atspi observe "$app_pid" "$case_dir" layout before-keys
            tab_actions_atspi focus-tab-a "$app_pid"
            tab_actions_atspi observe "$app_pid" "$case_dir" keys-tab-focused
            tab_actions_atspi key "$app_pid" Tab
            tab_actions_atspi observe "$app_pid" "$case_dir" keys-count-focused
            tab_actions_atspi key "$app_pid" Return
            tab_actions_atspi observe "$app_pid" "$case_dir" keys-count-1
            tab_actions_atspi key "$app_pid" Tab
            tab_actions_atspi observe "$app_pid" "$case_dir" keys-options-focused
            tab_actions_atspi key "$app_pid" space
            tab_actions_atspi observe "$app_pid" "$case_dir" keys-popup-open
            ;;
        tab-actions-narrow)
            tab_actions_atspi observe "$app_pid" "$case_dir" layout wide
            tab_actions_atspi narrow "$app_pid" "$case_dir" "$case_dir/layout-atspi.json"
            ;;
        tab-actions-drop)
            tab_actions_atspi observe "$app_pid" "$case_dir" layout before-drop
            tab_actions_atspi drag-step "$app_pid" "$case_dir/layout-atspi.json" 1
            tab_actions_atspi observe "$app_pid" "$case_dir" drop-1
            tab_actions_atspi drag-step "$app_pid" "$case_dir/drop-1-atspi.json" 2
            tab_actions_atspi observe "$app_pid" "$case_dir" drop-2
            ;;
        *)
            printf 'Unknown tabs-trailing-actions case %s\n' "$case_name" >&2
            return 1
            ;;
    esac

    tab_actions_close_clean
    "$python" "$feature_root/tabs-trailing-actions/checks.py" trace "$case_dir" "$slug"
}

prepare_case() {
    run_case "$case_name" tab_actions_case
}
