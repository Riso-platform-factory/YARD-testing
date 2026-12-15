# shellcheck shell=bash
yard_binary=pocket_tasks
yard_no_dev=yes
feature_build_script="$feature_root/$slug/build.py"

sample_prepare_home() {
    if [[ $case_name != *shell-tests && $case_name != *sample-tests && $case_name != *profile-lock ]]; then
        # Linux Unix sockets have a bounded pathname; artifact directory names
        # are longer than sun_path. Keep the real home short, then archive it.
        case_home=$(mktemp -d /tmp/yard-sample.XXXXXXXX)
        trap 'cleanup_case; sample_archive_home' EXIT
    fi
    # Product variables come from Pocket Tasks' product name, not YARD's.
    export POCKET_TASKS_HOME="${case_home:-$case_dir/home}"
    export POCKET_TASKS_LIFECYCLE="info,yard_shell=debug,yard_ui=debug,pocket_tasks_extension=debug"
}

sample_case() {
    sample_prepare_home
    case "$case_name" in
        *shell-tests) (cd "$source_dir" && "$python" "$scripts/sample-checks.py" shell-tests .) ;;
        *sample-tests) (cd "$source_dir" && "$python" "$scripts/sample-checks.py" sample-tests .) ;;
        *profile-lock) (cd "$source_dir" && "$python" "$scripts/sample-checks.py" profile-lock .) ;;
        *)
            start_app
            card sample 'Pocket Tasks'
            # Read native X11 protocol and the actual caption accessibility nodes.
            xprop -id "$yard_window" _NET_WM_PID _NET_WM_WINDOW_TYPE > "$case_dir/native-chrome.txt"
            grep -q "$app_pid" "$case_dir/native-chrome.txt"
            a11y name Close --pid "$app_pid"
            # GPUI follows the desktop's button layout; GNOME's default on
            # this X11 runner requests only Close. Inspect, never set, it.
            local layout
            layout=$(gsettings get org.gnome.desktop.wm.preferences button-layout)
            printf 'Desktop caption layout: %s\n' "$layout" >> "$case_dir/native-chrome.txt"
            if [[ $layout == *minimize* ]]; then a11y name Minimize --pid "$app_pid"; fi
            if [[ $layout == *maximize* ]]; then a11y name Maximize --pid "$app_pid"; fi
            timeout 5s xdotool key --clearmodifiers ctrl+shift+n
            trace window-open --minimum 2
            local second=''
            # window-open is logged before the native window is mapped.
            wait_until 15 sample_find_second_window
            timeout 5s xdotool windowactivate --sync "$second" key --clearmodifiers alt+F4
            wait_until 10 sample_one_window
            if [[ $case_name == *two-process ]]; then
                sleep 1
                "$python" "$scripts/sample-checks.py" snapshot "$POCKET_TASKS_HOME" --evidence "$case_dir/saved-before.json"
                (cd "$source_dir" && exec "$CARGO_TARGET_DIR/debug/pocket_tasks") > "$case_dir/second-stdout.log" 2> "$case_dir/second-stderr.log" &
                other_pid=$!
                wait_until 15 sample_second_exited
                wait "$other_pid"
                other_pid=''
                kill -0 "$app_pid"
                trace instance-request
                "$python" "$scripts/sample-checks.py" unchanged "$POCKET_TASKS_HOME" --evidence "$case_dir/saved-before.json"
            fi
            shot sample-final
            local close_after close_policy
            close_after=$(wc -l < "$POCKET_TASKS_HOME/logs/lifecycle.jsonl")
            timeout 5s xdotool windowactivate --sync "$yard_window" key --clearmodifiers alt+F4
            wait_until 15 sample_original_closed
            close_policy=$("$python" "$scripts/sample-checks.py" close-policy "$POCKET_TASKS_HOME" --after "$close_after")
            if [[ $close_policy == resident ]]; then
                # Preserve the native Close assertion even on a tray-backed
                # resident. A real forwarded activation reopens that same PID;
                # then production Quit must exit it cleanly.
                trace last-window-closed --field keep_alive=True
                (cd "$source_dir" && exec "$CARGO_TARGET_DIR/debug/pocket_tasks") > "$case_dir/reopen-stdout.log" 2> "$case_dir/reopen-stderr.log" &
                other_pid=$!
                wait_until 15 sample_second_exited
                wait "$other_pid"
                other_pid=''
                wait_until 15 find_window
                timeout 5s xdotool windowactivate --sync "$yard_window" key --clearmodifiers ctrl+q
            fi
            wait_until 15 sample_app_exited
            wait "$app_pid"
            app_pid=''
            ;;
    esac
}
sample_archive_home() {
    mkdir -p "$case_dir/home"
    cp -a "$case_home/." "$case_dir/home/"
    rm -rf -- "$case_home"
}
sample_find_second_window() {
    local ids wid
    ids=$(xdotool search --onlyvisible --pid "$app_pid" 2>/dev/null) || return 1
    for wid in $ids; do
        if [[ $wid != "$yard_window" ]]; then
            second=$wid
            return 0
        fi
    done
    return 1
}
sample_one_window() { [[ $(xdotool search --onlyvisible --pid "$app_pid" | wc -l) -eq 1 ]]; }
sample_original_closed() {
    ! kill -0 "$app_pid" 2>/dev/null || ! xdotool search --onlyvisible --pid "$app_pid" >/dev/null 2>&1
}
sample_second_exited() { ! kill -0 "$other_pid" 2>/dev/null; }
sample_app_exited() { ! kill -0 "$app_pid" 2>/dev/null; }
prepare_case() { run_case "$case_name" sample_case; }
