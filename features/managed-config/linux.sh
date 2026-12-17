# shellcheck shell=bash
managed_observe() {
    "$python" "$feature_root/$slug/linux-a11y.py" "$app_pid" snapshot "$case_dir/$1.json" &&
        "$python" "$feature_root/$slug/checks.py" tree "$managed_case" "$YARD_POLICY_FILE" "$case_dir/$1.json" --view "$1"
}

managed_case_run() {
    local managed_case=${case_name#managed-config-} section
    export YARD_POLICY_FILE="$source_dir/examples/managed_config_tour/policies/$managed_case.json"
    export "$tour_variable=$managed_case"
    start_app
    trace managed-config-tour-init
    wait_until 12 managed_observe card
    if [[ $managed_case == locked || $managed_case == updates ]]; then
        if [[ $managed_case == locked ]]; then click 'Open settings'
        else timeout 5s xdotool key --clearmodifiers ctrl+comma; fi
        trace settings-editor-open
        "$python" "$feature_root/settings-page/linux-a11y.py" "$app_pid" open "$case_dir/settings-open-atspi.json"
        local sections=(Appearance Network)
        if [[ $managed_case == updates ]]; then sections=(General); fi
        for section in "${sections[@]}"; do
            "$python" "$feature_root/$slug/linux-a11y.py" "$app_pid" section "$section"
            wait_until 12 managed_observe "$section"
        done
        timeout 5s xdotool key --clearmodifiers ctrl+w
        if [[ $managed_case == locked ]]; then
            click 'Change theme mode'
            trace managed-config-tour-change --message "change refused" --level INFO --event-field reason=managed
            wait_until 12 managed_observe refusal
        fi
    fi
    shot final
    # Stop the real process before the final full-log scan to include shutdown.
    stop_process "$app_pid"
    app_pid=''
    "$python" "$feature_root/$slug/checks.py" logs "$managed_case" "$YARD_POLICY_FILE" "$case_dir/home"
}

prepare_case() { run_case "$case_name" managed_case_run; }
