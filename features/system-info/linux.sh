# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

sysinfo_checks() {
    "$python" "$feature_root/$slug/checks.py" "$@"
}

sysinfo_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

sysinfo_read_clipboard() {
    local output
    output=$(timeout 5s xclip -selection clipboard -target UTF8_STRING -out 2>/dev/null) || return 1
    [[ -n $output ]] || return 1
    printf '%s' "$output" > "$case_dir/clipboard.txt"
}

system_info_copy_case() {
    local home="$case_dir/home"
    unset "$tour_variable"
    "$python" "$feature_root/i18n/checks.py" seed "$home" en
    start_app
    # Seed clipboard so we only read the result written by Copy System Information.
    printf 'yard-sysinfo-sentinel' | timeout 5s xclip -selection clipboard -in
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers ctrl+shift+p
    a11y name "Command palette" --pid "$app_pid"
    timeout 5s xdotool type --clearmodifiers -- "Copy System Information"
    sleep 0.3
    timeout 5s xdotool key --clearmodifiers Return
    wait_until 10 sysinfo_read_clipboard
    if grep -Fq 'yard-sysinfo-sentinel' "$case_dir/clipboard.txt"; then
        sleep 0.5
        wait_until 10 sysinfo_read_clipboard
    fi
    sysinfo_checks clipboard "$case_dir/clipboard.txt" "$home"
    shot final
    timeout 5s xdotool key --clearmodifiers ctrl+q
    wait_until 15 sysinfo_exited
    wait "$app_pid"
    app_pid=''
    sysinfo_checks trace "$home"
}

prepare_case() {
    run_case "$case_name" system_info_copy_case
}
