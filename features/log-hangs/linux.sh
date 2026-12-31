# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

hangs_checks() {
    "$python" "$feature_root/$slug/checks.py" "$@"
}

hangs_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

hangs_wait_warn() {
    hangs_checks warn "$home" "$source_dir" > "$case_dir/warn-check.txt" 2>&1
}

hangs_read_clipboard() {
    local output
    output=$(timeout 5s xclip -selection clipboard -target UTF8_STRING -out 2>/dev/null) || return 1
    [[ -n $output ]] || return 1
    printf '%s' "$output" > "$case_dir/clipboard.txt"
}

log_hangs_case() {
    local home="$case_dir/home"
    export "$tour_variable=hangs"
    "$python" "$feature_root/i18n/checks.py" seed "$home" en
    start_app
    card initial "Hangs and frame timing"
    printf 'yard-hangs-sentinel' | timeout 5s xclip -selection clipboard -in
    click "Block the UI for 6 seconds"
    # UI thread sleeps 6 s; hang monitor checks once a second, so wait up to 15 s.
    if ! wait_until 15 hangs_wait_warn; then
        cat "$case_dir/warn-check.txt" >&2 || true
        return 1
    fi
    cat "$case_dir/warn-check.txt"
    click "Copy Frame Timing"
    wait_until 10 hangs_read_clipboard
    if grep -Fq 'yard-hangs-sentinel' "$case_dir/clipboard.txt"; then
        sleep 0.5
        wait_until 10 hangs_read_clipboard
    fi
    hangs_checks clipboard "$case_dir/clipboard.txt"
    shot final
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers ctrl+q
    wait_until 15 hangs_exited
    wait "$app_pid"
    app_pid=''
    hangs_checks summary "$home" "$source_dir"
    hangs_checks trace "$home"
}

prepare_case() {
    run_case "$case_name" log_hangs_case
}
