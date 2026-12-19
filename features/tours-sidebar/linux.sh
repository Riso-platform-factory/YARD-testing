# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

tours_sidebar_exited() { ! kill -0 "$1" 2>/dev/null; }

tours_sidebar_atspi() {
    timeout 20s "$python" "$feature_root/tours-sidebar/linux-atspi.py" "$@"
}

tours_sidebar_seed() {
    "$python" "$feature_root/i18n/checks.py" seed "$1" "$2"
}

tours_sidebar_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window" || true
    timeout 5s xdotool key --clearmodifiers ctrl+shift+w
    wait_until 15 tours_sidebar_exited "$app_pid"
    wait "$app_pid" || true
    app_pid=''
}

tours_sidebar_case() {
    local home="$case_dir/home"
    local slug="${case_name#tours-sidebar-}"
    unset CACHE_TOUR
    tours_sidebar_seed "$home" en

    case "$case_name" in
        tours-sidebar-fresh)
            start_app
            tours_sidebar_atspi observe "$app_pid" "$case_dir" fresh en
            ;;
        tours-sidebar-open)
            start_app
            tours_sidebar_atspi observe "$app_pid" "$case_dir" fresh en
            tours_sidebar_atspi open-row "$app_pid"
            tours_sidebar_atspi observe "$app_pid" "$case_dir" opened en
            tours_sidebar_atspi close-tab "$app_pid"
            tours_sidebar_atspi observe "$app_pid" "$case_dir" closed en
            ;;
        tours-sidebar-enter)
            start_app
            tours_sidebar_atspi observe "$app_pid" "$case_dir" fresh en
            tours_sidebar_atspi focus-row "$app_pid"
            tours_sidebar_atspi observe "$app_pid" "$case_dir" row-focused en
            tours_sidebar_atspi enter "$app_pid"
            tours_sidebar_atspi observe "$app_pid" "$case_dir" entered en
            ;;
        tours-sidebar-variable)
            export CACHE_TOUR=1
            start_app
            tours_sidebar_atspi observe "$app_pid" "$case_dir" variable en
            unset CACHE_TOUR
            ;;
        tours-sidebar-vi)
            start_app
            tours_sidebar_atspi observe "$app_pid" "$case_dir" fresh en
            tours_sidebar_seed "$home" vi
            tours_sidebar_atspi observe "$app_pid" "$case_dir" vi vi
            tours_sidebar_seed "$home" en
            tours_sidebar_atspi observe "$app_pid" "$case_dir" restored-en en
            ;;
        *)
            printf 'Unknown tours-sidebar case %s\n' "$case_name" >&2
            return 1
            ;;
    esac

    tours_sidebar_close_clean
    "$python" "$feature_root/tours-sidebar/checks.py" trace "$case_dir" "$slug"
}

prepare_case() {
    run_case "$case_name" tours_sidebar_case
}
