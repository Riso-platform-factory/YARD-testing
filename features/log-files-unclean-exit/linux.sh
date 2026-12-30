# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

unclean_check() {
    "$python" "$feature_root/$slug/checks.py" "$@"
}

unclean_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

unclean_wait_b() {
    unclean_check launch-b "$home" "$prev_marker" > "$case_dir/launch-b-check.txt" 2>&1
}

unclean_exit_case() {
    local home="$case_dir/home" prev_marker
    unset "$tour_variable"

    # Launch A: wait for window, verify running marker, then SIGKILL.
    start_app
    prev_marker=$(unclean_check marker "$home")
    printf '%s\n' "$prev_marker" > "$case_dir/launch-a-running.txt"
    cp "$home/logs/yard.running" "$case_dir/launch-a.running"
    kill -KILL "$app_pid"
    wait "$app_pid" 2>/dev/null || true
    app_pid=''
    printf 'Killed launch A with SIGKILL (%s).\n' "$prev_marker"

    # Launch B: verify unclean-exit WARN and new running marker, then quit normally.
    start_app
    if ! wait_until 10 unclean_wait_b; then
        cat "$case_dir/launch-b-check.txt" >&2 || true
        return 1
    fi
    cat "$case_dir/launch-b-check.txt"
    cp "$home/logs/yard.log" "$case_dir/launch-b-yard.log"
    timeout 5s xdotool key --clearmodifiers ctrl+q
    wait_until 15 unclean_exited
    wait "$app_pid"
    app_pid=''
    unclean_check after-b "$home"
    cp "$home/logs/lifecycle.jsonl" "$case_dir/launch-b-lifecycle.jsonl"

    # Launch C: start and quit normally; no unclean-exit WARN in C's log lines.
    start_app
    timeout 5s xdotool key --clearmodifiers ctrl+q
    wait_until 15 unclean_exited
    wait "$app_pid"
    app_pid=''
    unclean_check launch-c "$home"
    printf 'Observed unclean-exit warning on B and clean exit on B and C.\n'
}

prepare_case() {
    run_case "$case_name" unclean_exit_case
}
