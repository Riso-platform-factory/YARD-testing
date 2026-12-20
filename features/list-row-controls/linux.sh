# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

rowctl_exited() { ! kill -0 "$1" 2>/dev/null; }

rowctl_atspi() {
    timeout 25s "$python" "$feature_root/list-row-controls/linux-atspi.py" "$@"
}

rowctl_seed() {
    "$python" "$feature_root/i18n/checks.py" seed "$1" "$2"
}

rowctl_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window" || true
    timeout 5s xdotool key --clearmodifiers ctrl+shift+w
    wait_until 15 rowctl_exited "$app_pid"
    wait "$app_pid" || true
    app_pid=''
}

rowctl_case() {
    local home="$case_dir/home"
    local slug="${case_name#rowctl-}"
    rowctl_seed "$home" en
    export "$tour_variable=controls"
    start_app
    unset "$tour_variable"

    case "$case_name" in
        rowctl-tree)
            rowctl_atspi observe "$app_pid" "$case_dir" tree
            ;;
        rowctl-tab)
            rowctl_atspi observe "$app_pid" "$case_dir" tree before-tab
            rowctl_atspi focus-list "$app_pid"
            rowctl_atspi observe "$app_pid" "$case_dir" list-row0
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-option-1
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-approve
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-hold
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-evidence
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-pin
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-left-list
            ;;
        rowctl-back)
            rowctl_atspi observe "$app_pid" "$case_dir" tree before-back
            rowctl_atspi focus-list "$app_pid"
            rowctl_atspi observe "$app_pid" "$case_dir" list-row0 back-list-start
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-option-1 back-option-1-a
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-approve back-approve-a
            rowctl_atspi key "$app_pid" Escape
            rowctl_atspi observe "$app_pid" "$case_dir" list-row0 back-after-escape
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-option-1 back-option-1-b
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-approve back-approve-b
            rowctl_atspi key "$app_pid" Down
            rowctl_atspi observe "$app_pid" "$case_dir" back-row1
            rowctl_atspi key "$app_pid" Up
            rowctl_atspi observe "$app_pid" "$case_dir" list-row0 back-row0-return
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-option-1 back-first-control
            rowctl_atspi key "$app_pid" shift+Tab
            rowctl_atspi observe "$app_pid" "$case_dir" list-row0 back-after-shift-tab
            ;;
        rowctl-act)
            rowctl_atspi observe "$app_pid" "$case_dir" tree before-act
            rowctl_atspi click-option2 "$app_pid" "$case_dir/before-act-atspi.json"
            rowctl_atspi observe "$app_pid" "$case_dir" act-option-2
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" act-send-focused
            rowctl_atspi key "$app_pid" Return
            rowctl_atspi observe "$app_pid" "$case_dir" act-after-send
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" act-approve-focused
            rowctl_atspi key "$app_pid" space
            rowctl_atspi observe "$app_pid" "$case_dir" act-after-approve
            ;;
        rowctl-remove)
            rowctl_atspi observe "$app_pid" "$case_dir" tree before-remove
            rowctl_atspi focus-list "$app_pid"
            rowctl_atspi observe "$app_pid" "$case_dir" list-row0 remove-list-row0
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-option-1 remove-option-1
            rowctl_atspi key "$app_pid" Tab
            rowctl_atspi observe "$app_pid" "$case_dir" tab-approve remove-approve-focused
            rowctl_atspi remove-and-refocus "$app_pid" "$case_dir/remove-approve-focused-atspi.json"
            rowctl_atspi observe "$app_pid" "$case_dir" remove-after
            ;;
        *)
            printf 'Unknown list-row-controls case %s\n' "$case_name" >&2
            return 1
            ;;
    esac

    rowctl_close_clean
    "$python" "$feature_root/list-row-controls/checks.py" trace "$case_dir" "$slug"
}

prepare_case() {
    run_case "$case_name" rowctl_case
}
