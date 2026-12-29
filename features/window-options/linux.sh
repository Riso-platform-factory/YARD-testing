# shellcheck shell=bash
source "$scripts/tour-case.sh"

session_check() {
    "$python" "$feature_root/window-options/checks.py" "$1" "$case_dir/home" "$case_dir/session-expected.json"
}

session_two_windows() {
    second=$(xdotool search --onlyvisible --pid "$app_pid" | awk -v first="$first" '$1 != first {print; exit}')
    [[ -n $second ]]
}

window_session_case() {
    export "$tour_variable=sizes"
    start_app
    local first=$yard_window second=''
    timeout 5s xdotool windowactivate --sync "$first"
    timeout 5s xdotool windowsize --sync "$first" 1000 700
    trace session-save --field windows=1
    sleep 0.5
    timeout 5s xdotool key --clearmodifiers ctrl+shift+n
    wait_until 10 session_two_windows
    timeout 5s xdotool windowactivate --sync "$second"
    wait_until 8 session_check baseline
    timeout 5s xdotool windowsize --sync "$first" 780 560
    [[ $(xdotool getactivewindow) -eq $second ]]
    [[ $(xdotool getwindowgeometry --shell "$first" | sed -n 's/^WIDTH=//p') -eq 780 ]]
    sleep 1
    session_check inactive
    timeout 8s import -window "$first" "$case_dir/session-inactive-crop.png"
    timeout 5s xdotool windowsize --sync "$second" 1040 740
    wait_until 8 session_check active
    quit_window_session
    session_check final
}

quit_window_session() {
    timeout 5s xdotool key --clearmodifiers ctrl+q
    trace app-quit
    session_exited() { ! kill -0 "$app_pid" 2>/dev/null; }
    wait_until 15 session_exited
    wait "$app_pid"
    app_pid=''
}

observe_placement() {
    "$python" "$feature_root/window-options/x11.py" observe "$yard_window" |
        "$python" "$feature_root/window-options/checks.py" observe "$case_dir" "$1" linux
}

window_restart_case() {
    export "$tour_variable=sizes"
    local phase after
    mkdir "$case_dir/home"
    for phase in A B C; do
        start_app
        trace window-options-tour-init
        if [[ $phase == A ]]; then
            after=$(wc -l < "$YARD_HOME/logs/lifecycle.jsonl")
            timeout 5s xdotool windowsize --sync "$yard_window" 860 560
            timeout 5s xdotool windowmove --sync "$yard_window" 80 64
            trace window-bounds-save --field state=windowed --message saved --after-line "$after"
            if [[ $case_name == window-restart-maximized ]]; then
                sleep 0.5
                observe_placement before_maximize
                timeout 5s "$python" "$feature_root/window-options/x11.py" maximize "$yard_window"
            fi
        fi
        # Allow xfwm4 configure/property events and YARD's debounced save to settle.
        sleep 1
        observe_placement "$phase"
        [[ $(xdotool getactivewindow) -eq $yard_window ]]
        quit_window_session
        "$python" "$feature_root/window-options/checks.py" quit "$case_dir" "$phase" linux
    done
}

prepare_case() {
    if [[ $case_name == window-session-active-bounds ]]; then
        run_case "$case_name" window_session_case
    elif [[ $case_name == window-restart-* ]]; then
        run_case "$case_name" window_restart_case
    else
        run_case "$case_name" tour_case
    fi
}
