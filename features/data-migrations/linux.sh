# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
migration_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

migration_focus_for_quit() {
    local chooser active actual expected
    chooser=$(xdotool search --onlyvisible --name '^Open With' | head -n 1) || chooser=''
    if [[ -n $chooser ]]; then
        shot reveal-open-with
        printf 'Dismissing the runner Open With chooser before quitting YARD.\n'
        timeout 5s xdotool windowactivate --sync "$chooser" || return
        timeout 5s xdotool key --window "$chooser" --clearmodifiers Escape || return
        return 1
    fi
    timeout 5s xdotool windowactivate --sync "$yard_window" || return
    active=$(xdotool getactivewindow) || return
    [[ $active =~ ^(0[xX][[:xdigit:]]+|[0-9]+)$ && $yard_window =~ ^(0[xX][[:xdigit:]]+|[0-9]+)$ ]] || return 1
    actual=$active expected=$yard_window
    [[ $active == 0[xX]* ]] || actual=$((10#$active))
    [[ $yard_window == 0[xX]* ]] || expected=$((10#$yard_window))
    (( actual != 0 && actual == expected ))
}

migration_case() {
    local mode=${case_name#migration-} warning='Some saved files are from a newer version or could not be read. They were left untouched.'
    local action='Show folder' file
    case "$mode" in
        inactive) unset "$tour_variable" ;;
        newer-vi)
            mode=newer
            warning='Một số tệp đã lưu thuộc phiên bản mới hơn hoặc không đọc được. Chúng được giữ nguyên.'
            action='Mở thư mục'
            mkdir -p "$case_dir/home/config"
            printf '{"language":{"locale":"vi"}}\n' >"$case_dir/home/config/settings.json"
            export "$tour_variable=$mode" ;;
        reveal) mode=newer; export "$tour_variable=newer" ;;
        clean)
            mkdir -p "$case_dir/home/data"
            for file in state window; do
                printf '{"version":99}\n' > "$case_dir/home/data/$file.json"
            done
            export "$tour_variable=clean" ;;
        *) export "$tour_variable=$mode" ;;
    esac
    start_app
    if [[ $mode != inactive ]]; then trace migrate-tour-init --field "case=$mode"; fi
    if [[ $mode == newer ]]; then
        a11y name "$warning" --pid "$app_pid"
        a11y name "$action" --pid "$app_pid"
        shot warning
        trace toast-show --field kind=warning --message 'timer started'
        if [[ $case_name == migration-reveal ]]; then
            click "$action"
            trace external-open --field kind=reveal --message 'handed off'
        fi
    else
        a11y absent "$warning" --pid "$app_pid"
        shot no-warning
    fi
    wait_until 15 migration_focus_for_quit
    printf 'Sending XTEST Ctrl+Q to the verified active YARD window.\n'
    timeout 5s xdotool key --clearmodifiers ctrl+q
    trace app-quit --timeout 15
    wait_until 15 migration_exited
    wait "$app_pid"
    app_pid=''
    "$python" "$feature_root/data-migrations/checks.py" "$case_name" "$YARD_HOME"
    if [[ $case_name == migration-reveal ]]; then
        printf 'The toast action handed off the data folder. This X11 runner has no configured file manager to verify the opened folder.\n'
        return 77
    fi
}

prepare_case() { run_case "$case_name" migration_case; }
