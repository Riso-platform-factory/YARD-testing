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
    if [[ $output == *yard-sysinfo-sentinel* ]]; then
        printf 'Copy System Information has not replaced the clipboard sentinel.\n' >&2
        return 1
    fi
}

system_info_copy_case() {
    local home="$case_dir/home"
    unset "$tour_variable"
    "$python" "$feature_root/i18n/checks.py" seed "$home" en
    start_app
    trace app-running
    # Seed clipboard so we only read the result written by Copy System Information.
    printf 'yard-sysinfo-sentinel' | timeout 5s xclip -selection clipboard -in
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers ctrl+shift+p
    a11y name "Command palette" --pid "$app_pid"
    timeout 16s "$python" "$feature_root/keyboard-navigation/linux-atspi.py" click --pid "$app_pid" --name Command >/dev/null
    # The adapter reports the query's active result as native focus (S34).
    timeout 16s "$python" "$feature_root/keyboard-navigation/linux-atspi.py" wait-focus --pid "$app_pid" --role 'entry,list item' > "$case_dir/palette-focus-before.json"
    timeout 5s xdotool key --clearmodifiers ctrl+a
    timeout 5s xdotool type --clearmodifiers --delay 25 -- "Copy System Information"
    timeout 16s "$python" "$feature_root/keyboard-navigation/linux-atspi.py" find --pid "$app_pid" --name Command --text "Copy System Information" > "$case_dir/palette-entry.json"
    timeout 16s "$python" "$feature_root/keyboard-navigation/linux-atspi.py" wait-focus --pid "$app_pid" --name "Copy System Information" --role 'list item' > "$case_dir/palette-focus-ready.json"
    timeout 5s xdotool key --clearmodifiers Return
    if ! wait_until 10 sysinfo_read_clipboard; then
        printf 'Copy System Information did not replace the clipboard sentinel with a report.\n' >&2
        return 1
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
