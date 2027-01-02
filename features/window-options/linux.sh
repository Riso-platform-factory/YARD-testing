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

window_new_inherits_active_case() {
    export "$tour_variable=sizes"
    local mode first second after first_json second_json deadline
    for mode in resized maximized; do
        if [[ $mode == maximized ]]; then
            mv "$case_dir/home" "$case_dir/resized-home"
        fi
        mkdir -p "$case_dir/home"
        start_app
        trace window-options-tour-init
        first=$yard_window
        second=''
        timeout 5s xdotool windowactivate --sync "$first"
        if [[ $mode == resized ]]; then
            timeout 5s xdotool windowsize --sync "$first" 920 620
            timeout 5s xdotool windowmove --sync "$first" 80 64
            trace session-save --field windows=1
            sleep 0.5
        else
            after=$(wc -l < "$YARD_HOME/logs/lifecycle.jsonl")
            timeout 5s xdotool windowsize --sync "$first" 860 560
            timeout 5s xdotool windowmove --sync "$first" 80 64
            trace window-bounds-save --field state=windowed --message saved --after-line "$after"
            sleep 0.5
            timeout 5s "$python" "$feature_root/window-options/x11.py" maximize "$first"
            sleep 1
        fi
        first_json=$("$python" "$feature_root/window-options/x11.py" observe "$first")
        after=$(wc -l < "$YARD_HOME/logs/lifecycle.jsonl")
        timeout 5s xdotool key --clearmodifiers ctrl+shift+n
        wait_until 10 session_two_windows
        timeout 5s xdotool windowactivate --sync "$second"
        if [[ $mode == maximized ]]; then
            deadline=$((SECONDS + 6))
            while (( SECONDS < deadline )); do
                second_json=$("$python" "$feature_root/window-options/x11.py" observe "$second")
                if "$python" -c 'import json, sys; raise SystemExit(0 if json.loads(sys.argv[1])["state"] == "maximized" else 1)' "$second_json"; then
                    break
                fi
                sleep 0.25
            done
        else
            sleep 0.5
            second_json=$("$python" "$feature_root/window-options/x11.py" observe "$second")
        fi
        "$python" "$feature_root/window-options/checks.py" inherits-active \
            "$case_dir/home" "$([[ $mode == resized ]] && echo windowed || echo maximized)" \
            "$first_json" "$second_json" "$after" linux
        quit_window_session
    done
}

window_frame_drag() {
    local x0=$1 y0=$2 dx=$3 dy=$4 step cx cy
    timeout 5s xdotool mousemove "$x0" "$y0" mousedown 1
    for step in 1 2 3 4 5; do
        cx=$((x0 + dx * step / 5))
        cy=$((y0 + dy * step / 5))
        timeout 5s xdotool mousemove "$cx" "$cy"
        sleep 0.04
    done
    timeout 5s xdotool mouseup 1
    sleep 0.25
}

window_frame_resize_case() {
    export "$tour_variable=sizes"
    start_app
    trace window-options-tour-init
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool windowsize --sync "$yard_window" 860 560
    timeout 5s xdotool windowmove --sync "$yard_window" 120 90
    sleep 0.4

    local initial gtk_json xwin_json points_json cursor_json cursor_name
    initial=$("$python" "$feature_root/window-options/x11.py" observe "$yard_window")
    gtk_json=$("$python" -c 'import json, sys; print(json.dumps(json.loads(sys.argv[1]).get("gtk_extents")))' "$initial")
    if [[ $gtk_json == null || $gtk_json == '[0, 0, 0, 0]' ]]; then
        quit_window_session
        printf 'Window has server-side decorations or zero _GTK_FRAME_EXTENTS (%s); client resize frame cannot be tested.\n' "$gtk_json"
        return 77
    fi
    if ! cursor_json=$("$python" "$feature_root/window-options/x11.py" cursor 2>&1); then
        quit_window_session
        printf 'Cannot read X11 cursor name via libXfixes: %s\n' "$cursor_json"
        return 77
    fi

    local edge mode px py dx dy before after_obs before_rect after_rect
    for edge in top bottom left right top-left top-right bottom-left bottom-right; do
        for mode in edge inner; do
            timeout 5s xdotool windowmove --sync "$yard_window" 120 90
            timeout 5s xdotool windowsize --sync "$yard_window" 860 560
            sleep 0.2
            before=$("$python" "$feature_root/window-options/x11.py" observe "$yard_window")
            xwin_json=$("$python" -c 'import json, sys; print(json.dumps(json.loads(sys.argv[1])["x_window"]))' "$before")
            gtk_json=$("$python" -c 'import json, sys; print(json.dumps(json.loads(sys.argv[1])["gtk_extents"]))' "$before")
            points_json=$("$python" "$feature_root/window-options/checks.py" frame-points "$xwin_json" "$gtk_json")
            read -r px py dx dy <<< "$("$python" -c 'import json, sys
p = json.loads(sys.argv[1])[sys.argv[2]]
pt = p[sys.argv[3]]
print(pt[0], pt[1], p["dx"], p["dy"])' "$points_json" "$edge" "$mode")"
            timeout 5s xdotool mousemove "$px" "$py"
            sleep 0.15
            cursor_json=$("$python" "$feature_root/window-options/x11.py" cursor)
            cursor_name=$("$python" -c 'import json, sys; print(json.loads(sys.argv[1])["name"])' "$cursor_json")
            if [[ -z $cursor_name ]]; then
                quit_window_session
                printf 'XFixes returned an empty cursor name at %s (%s) and image matching could not identify it: %s\n' "$edge" "$mode" "$cursor_json"
                return 77
            fi
            "$python" "$feature_root/window-options/checks.py" frame-cursor "$edge" "$cursor_name" "$mode"
            window_frame_drag "$px" "$py" "$dx" "$dy"
            after_obs=$("$python" "$feature_root/window-options/x11.py" observe "$yard_window")
            before_rect=$("$python" -c 'import json, sys; print(json.dumps(json.loads(sys.argv[1])["x_window"]))' "$before")
            after_rect=$("$python" -c 'import json, sys; print(json.dumps(json.loads(sys.argv[1])["x_window"]))' "$after_obs")
            "$python" "$feature_root/window-options/checks.py" frame-delta "$edge" "$before_rect" "$after_rect" "$mode"
        done
    done
    printf 'Verified resize cursor and drag delta on all 8 edges/corners, and non-resize inside the frame.\n'
    quit_window_session
}

wait_decorations_state() {
    local mode=$1 observed
    observed=$("$python" "$feature_root/window-options/x11.py" observe "$yard_window" 2>/dev/null) || return 1
    "$python" "$feature_root/window-options/checks.py" decorations-state "$mode" "$observed" >/dev/null 2>&1
}

wait_decorations_trace() {
    "$python" "$feature_root/window-options/checks.py" decorations-trace "$case_dir/home" "$1" >/dev/null 2>&1
}

window_client_buttons() {
    local layout
    layout=$(gsettings get org.gnome.desktop.wm.preferences button-layout)
    printf 'Desktop caption layout: %s\n' "$layout"
    a11y name Close --pid "$app_pid" --role 'push button'
    if [[ $layout == *minimize* ]]; then a11y name Minimize --pid "$app_pid" --role 'push button'; fi
    if [[ $layout == *maximize* ]]; then a11y name Maximize --pid "$app_pid" --role 'push button'; fi
}

window_decorations_case() {
    export "$tour_variable=sizes"
    start_app
    trace window-options-tour-init
    timeout 5s xdotool windowactivate --sync "$yard_window"
    test ! -e "$YARD_HOME/config/settings.json"

    # 1. Default (no setting): client decorations, YARD window buttons present.
    wait_until 10 wait_decorations_state client
    local initial_json server_json client_json
    initial_json=$("$python" "$feature_root/window-options/x11.py" observe "$yard_window")
    printf 'Initial decorations: %s\n' "$initial_json"
    "$python" "$feature_root/window-options/checks.py" decorations-state client "$initial_json"
    window_client_buttons
    "$python" "$feature_root/window-options/checks.py" decorations-trace "$case_dir/home" ''
    shot decorations-initial

    # 2. Switch live to server decorations: trace group, xfwm4 frame appears, YARD buttons gone.
    "$python" "$feature_root/window-options/checks.py" write-decorations "$case_dir/home" server
    wait_until 10 wait_decorations_trace server
    wait_until 10 wait_decorations_state server
    server_json=$("$python" "$feature_root/window-options/x11.py" observe "$yard_window")
    printf 'Server decorations: %s\n' "$server_json"
    "$python" "$feature_root/window-options/checks.py" decorations-state server "$server_json"
    "$python" "$feature_root/window-options/checks.py" decorations-trace "$case_dir/home" server
    a11y absent Minimize --pid "$app_pid"
    a11y absent Maximize --pid "$app_pid"
    a11y absent Close --pid "$app_pid"
    shot decorations-server

    # 3. Switch live back to client decorations: second trace group, initial state restored.
    "$python" "$feature_root/window-options/checks.py" write-decorations "$case_dir/home" client
    wait_until 10 wait_decorations_trace server,client
    wait_until 10 wait_decorations_state client
    client_json=$("$python" "$feature_root/window-options/x11.py" observe "$yard_window")
    printf 'Client decorations: %s\n' "$client_json"
    "$python" "$feature_root/window-options/checks.py" decorations-state client "$client_json"
    "$python" "$feature_root/window-options/checks.py" decorations-trace "$case_dir/home" server,client
    window_client_buttons
    shot decorations-client

    # 4. Quit cleanly and confirm no YARD ERROR lines in yard.log.
    quit_window_session
    "$python" "$feature_root/window-options/checks.py" decorations-errors "$case_dir/home"
}

prepare_case() {
    if [[ $case_name == window-session-active-bounds ]]; then
        run_case "$case_name" window_session_case
    elif [[ $case_name == window-restart-* ]]; then
        run_case "$case_name" window_restart_case
    elif [[ $case_name == window-new-inherits-active ]]; then
        run_case "$case_name" window_new_inherits_active_case
    elif [[ $case_name == window-frame-resize ]]; then
        run_case "$case_name" window_frame_resize_case
    elif [[ $case_name == window-decorations ]]; then
        run_case "$case_name" window_decorations_case
    else
        run_case "$case_name" tour_case
    fi
}
