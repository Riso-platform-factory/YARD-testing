# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

grow_exited() { ! kill -0 "$1" 2>/dev/null; }

grow_seed() {
    "$python" "$feature_root/i18n/checks.py" seed "$1" "$2"
}

grow_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window" || true
    timeout 5s xdotool key --clearmodifiers ctrl+shift+w
    wait_until 15 grow_exited "$app_pid"
    wait "$app_pid" || true
    app_pid=''
}

grow_case() {
    local home="$case_dir/home"
    local slug="${case_name#grow-}"
    grow_seed "$home" en
    export "$tour_variable=grow"
    start_app
    unset "$tour_variable"

    timeout 75s "$python" "$feature_root/text-area-grow/linux-atspi.py" run "$app_pid" "$case_dir" "$slug"

    grow_close_clean
    "$python" "$feature_root/text-area-grow/checks.py" trace "$case_dir" "$slug" linux
}

prepare_case() {
    run_case "$case_name" grow_case
}
