# shellcheck shell=bash
yard_binary=pocket_tasks
yard_no_dev=yes
feature_build_script="$feature_root/$slug/build.py"

sample_case() {
    case "$case_name" in
        *shell-tests) (cd "$source_dir" && "$python" "$scripts/sample-checks.py" shell-tests .) ;;
        *sample-tests) (cd "$source_dir" && "$python" "$scripts/sample-checks.py" sample-tests .) ;;
        *)
            start_app
            card sample 'Tasks'
            # Read native X11 protocol and the actual caption accessibility nodes.
            xprop -id "$yard_window" _NET_WM_PID _NET_WM_WINDOW_TYPE > "$case_dir/native-chrome.txt"
            grep -q "$app_pid" "$case_dir/native-chrome.txt"
            a11y name Close --pid "$app_pid"
            a11y name Minimize --pid "$app_pid"
            a11y name Maximize --pid "$app_pid"
            timeout 5s xdotool key --clearmodifiers ctrl+shift+n
            trace window-open --minimum 2
            local second
            second=$(xdotool search --onlyvisible --pid "$app_pid" | grep -vx "$yard_window" | head -1)
            [[ -n $second ]]
            timeout 5s xdotool windowactivate --sync "$second" key --clearmodifiers alt+F4
            wait_until 10 sample_one_window
            if [[ $case_name == *two-process ]]; then
                sleep 1
                "$python" "$scripts/sample-checks.py" snapshot "$case_dir/home" --evidence "$case_dir/saved-before.json"
                (cd "$source_dir" && exec "$CARGO_TARGET_DIR/debug/pocket_tasks") > "$case_dir/second-stdout.log" 2> "$case_dir/second-stderr.log" &
                other_pid=$!
                wait_until 15 sample_second_exited
                wait "$other_pid"
                other_pid=''
                kill -0 "$app_pid"
                "$python" "$scripts/sample-checks.py" unchanged "$case_dir/home" --evidence "$case_dir/saved-before.json"
            fi
            shot sample-final
            timeout 5s xdotool windowactivate --sync "$yard_window" key --clearmodifiers alt+F4
            wait_until 15 sample_app_exited
            wait "$app_pid"
            app_pid=''
            ;;
    esac
}
sample_one_window() { [[ $(xdotool search --onlyvisible --pid "$app_pid" | wc -l) -eq 1 ]]; }
sample_second_exited() { ! kill -0 "$other_pid" 2>/dev/null; }
sample_app_exited() { ! kill -0 "$app_pid" 2>/dev/null; }
prepare_case() { run_case "$case_name" sample_case; }
