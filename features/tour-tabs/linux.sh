# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
tour_tabs_gone() { ! kill -0 "$app_pid" 2>/dev/null; }
tour_tabs_run() {
    start_app
    "$python" "$feature_root/tour-tabs/linux-atspi.py" "$app_pid" "$case_dir" "$1"
    timeout 5s xdotool key --clearmodifiers ctrl+shift+w
    wait_until 15 tour_tabs_gone
    wait "$app_pid"
    app_pid=''
    "$python" "$feature_root/tour-tabs/checks.py" trace "$case_dir" "$1"
}
tour_tabs_case() (
    local scenario=${case_name#tour-tabs-} home="$case_dir/home"
    unset "$tour_variable" DATA_TABLE_TOUR RICH_TEXT_TOUR
    tour_tabs_cleanup() {
        unset DATA_TABLE_TOUR RICH_TEXT_TOUR
        "$python" "$feature_root/i18n/checks.py" seed "$home" en
        if [[ -n ${app_pid:-} ]] && kill -0 "$app_pid" 2>/dev/null; then
            timeout 5s xdotool windowactivate --sync "$yard_window" || true
            timeout 5s xdotool key --clearmodifiers ctrl+shift+w || true
            wait_until 5 tour_tabs_gone || kill "$app_pid"
        fi
    }
    trap tour_tabs_cleanup EXIT
    "$python" "$feature_root/i18n/checks.py" seed "$home" en
    if [[ $scenario == language ]]; then "$python" "$feature_root/i18n/checks.py" seed "$home" vi; fi
    if [[ $scenario == variables ]]; then export DATA_TABLE_TOUR=selection RICH_TEXT_TOUR=links; fi
    tour_tabs_run "$scenario"
    if [[ $scenario == variables ]]; then
        unset RICH_TEXT_TOUR
        export DATA_TABLE_TOUR=s45-unknown
        case_dir="$case_dir/unknown"
        mkdir -p "$case_dir/home"
        tour_tabs_run unknown
    fi
)
prepare_case() { run_case "$case_name" tour_tabs_case; }
