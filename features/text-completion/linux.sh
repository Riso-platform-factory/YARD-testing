# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

complete_exited() { ! kill -0 "$1" 2>/dev/null; }

complete_seed() {
    "$python" "$feature_root/i18n/checks.py" seed "$1" "$2"
}

complete_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window" || true
    timeout 5s xdotool key --clearmodifiers ctrl+shift+w
    wait_until 15 complete_exited "$app_pid"
    wait "$app_pid" || true
    app_pid=''
}

complete_case() {
    local home="$case_dir/home"
    local slug="${case_name#complete-}"
    complete_seed "$home" en
    export "$tour_variable=complete"
    start_app
    unset "$tour_variable"

    timeout 75s "$python" "$feature_root/text-completion/linux-atspi.py" run "$app_pid" "$case_dir" "$slug"

    complete_close_clean
    "$python" "$feature_root/text-completion/checks.py" trace "$case_dir" "$slug" linux
}

prepare_case() {
    run_case "$case_name" complete_case
}
