# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
migration_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

migration_window_number() {
    local value=$1
    [[ $value =~ ^(0[xX][[:xdigit:]]+|[0-9]+)$ ]] || return 1
    if [[ $value == 0[xX]* ]]; then printf '%d' "$((value))";
    else printf '%d' "$((10#$value))"; fi
}

migration_chooser_gone() {
    local windows candidate
    windows=$(xdotool search --onlyvisible --name '^Open With') || return 0
    for candidate in $windows; do
        [[ $candidate != "$1" ]] || return 1
    done
}

migration_focus_for_quit() {
    local chooser active actual expected chooser_id chooser_pid attempt
    chooser=$(xdotool search --onlyvisible --name '^Open With' | head -n 1) || chooser=''
    if [[ -n $chooser ]]; then
        chooser_id=$(migration_window_number "$chooser") || return
        expected=$(migration_window_number "$yard_window") || return
        chooser_pid=$(xdotool getwindowpid "$chooser") || return
        if [[ ! $chooser_pid =~ ^[0-9]+$ ]]; then
            printf 'Refusing to dismiss a chooser with no process identity.\n' >&2
            return 1
        fi
        if (( chooser_id == 0 || chooser_id == expected || 10#$chooser_pid == 0 || 10#$chooser_pid == app_pid )); then
            printf 'Refusing to dismiss a YARD-owned or unidentified chooser window.\n' >&2
            return 1
        fi
        if [[ -z ${migration_chooser_shot:-} ]]; then
            shot reveal-open-with || return
            migration_chooser_shot=yes
        fi
        printf 'Dismissing the runner Open With chooser before quitting YARD.\n'
        timeout 5s xdotool windowactivate --sync "$chooser" || return
        timeout 5s xdotool key --clearmodifiers Escape || return
        for attempt in {1..5}; do
            if migration_chooser_gone "$chooser"; then
                printf 'Open With chooser dismissed by XTEST Escape.\n'
                return 1
            fi
            sleep 0.1
        done
        printf 'Escape did not dismiss the chooser; requesting chooser-only windowclose.\n'
        timeout 5s xdotool windowclose "$chooser" || return
        wait_until 2 migration_chooser_gone "$chooser" || return
        printf 'Open With chooser dismissed by chooser-only windowclose.\n'
        return 1
    fi
    timeout 5s xdotool windowactivate --sync "$yard_window" || return
    active=$(xdotool getactivewindow) || return
    actual=$(migration_window_number "$active") || return
    expected=$(migration_window_number "$yard_window") || return
    (( actual != 0 && actual == expected ))
}

migration_case() {
    local migration_chooser_shot=''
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
