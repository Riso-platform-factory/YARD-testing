# shellcheck shell=bash
markdown_exited() { ! kill -0 "$1" 2>/dev/null; }
markdown_case() {
    local value=1 slug
    slug=$(printf '%s' "$case_name" | sed 's/^markdown-//')
    [[ $case_name != markdown-stream ]] || value=stream
    [[ $case_name != markdown-large ]] || value=large
    "$python" "$feature_root/i18n/checks.py" seed "$case_dir/home" en
    export "$tour_variable=$value"
    start_app
    unset "$tour_variable"
    local driver_status=0
    timeout 90s "$python" "$feature_root/markdown/linux-atspi.py" "$app_pid" "$case_dir" "$slug" || driver_status=$?
    if (( driver_status != 0 && driver_status != 77 )); then
        return "$driver_status"
    fi
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers ctrl+shift+w
    wait_until 15 markdown_exited "$app_pid"
    wait "$app_pid"
    app_pid=''
    "$python" "$feature_root/markdown/checks.py" trace "$case_dir" "$slug" || return $?
    return "$driver_status"
}
prepare_case() { run_case "$case_name" markdown_case; }
