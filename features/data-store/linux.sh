# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
data_check() {
    "$python" "$feature_root/data-store/checks.py" "$@"
}

data_capture() {
    local name=$1
    shift
    local image="$case_dir/$name.png"
    timeout 8s import -window "$yard_window" -resize 200% "$image" &&
        data_check screen tesseract "$image" "$@"
}

data_screen() {
    local name=$1
    shift
    timeout 5s xdotool windowactivate --sync "$yard_window"
    wait_until 10 data_capture "$name" "$@" >/dev/null
    printf '%s.png: observed %s\n' "$name" "$*"
}

data_click() {
    local name=$1 label=$2 point x y
    timeout 5s xdotool windowactivate --sync "$yard_window"
    point=$(wait_until 10 data_capture "$name" "$label")
    read -r x y <<< "$point"
    timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
    printf 'Clicked %s at (%s, %s) in window %s\n' "$label" "$x" "$y" "$yard_window"
}

data_exited() {
    ! kill -0 "$1" 2>/dev/null
}

data_quit() {
    local pid=$1 window=$2
    timeout 5s xdotool windowactivate --sync "$window"
    timeout 5s xdotool key --clearmodifiers ctrl+q
    wait_until 15 data_exited "$pid"
    wait "$pid"
}

data_second_ready() {
    data_exited "$other_pid" || {
        second_window=$(xdotool search --onlyvisible --pid "$other_pid" | sed -n '1p')
        [[ -n $second_window ]]
    }
}

data_two_processes() {
    local first_window=$yard_window second_window=''
    local -a first_note=('Note 1 (not done)') second_note=('Note 2 (not done)')
    data_screen first-ready 'Data tour' ok '!Note 1 (not done)'
    (cd "$source_dir" && exec "$CARGO_TARGET_DIR/debug/yard" dev) >second-stdout.log 2>second-stderr.log &
    other_pid=$!
    wait_until 25 data_second_ready
    if [[ -z $second_window ]]; then
        wait "$other_pid"
        other_pid=''
        trace instance-request --message received --event-field urls=0
        data_screen first-after-handoff 'Data tour' ok
        data_click first-add 'Add note'
        data_screen first-note 'Data tour' ok "${first_note[@]}"
        mode=forwarded
        printf 'Second launch handed over to the first and exited successfully.\n'
        return
    fi

    mode=concurrent
    yard_window=$second_window
    data_screen second-ready 'Data tour' ok
    yard_window=$first_window
    data_click first-add 'Add note'
    data_screen first-note 'Data tour' ok "${first_note[@]}" '!Note 2 (not done)'
    yard_window=$second_window
    data_click second-add 'Add note'
    data_screen second-notes 'Data tour' ok "${first_note[@]}" "${second_note[@]}"
    yard_window=$first_window
    data_click first-add-again 'Add note'
    data_screen first-notes 'Data tour' ok "${first_note[@]}" "${second_note[@]}" 'Note 3 (not done)'
    data_quit "$other_pid" "$second_window"
    other_pid=''
    printf 'Both windows observed notes written by the other process.\n'
}

data_case() {
    local home=${case_home:-$case_dir/home} tour=on mode=single before after
    local -a notes=('Note 1 (done)' 'Note 2 (not done)')
    data_check prepare "$home" "$case_name"
    case "$case_name" in
        old-newer|corrupt-file)
            before=$(data_check hashes "$home")
            printf 'Before start SHA-256\n%s\n' "$before"
            ;;
    esac
    case "$case_name" in
        old-newer) tour=old ;;
        peek-refused) tour=peek ;;
    esac
    export "$tour_variable=$tour"
    export YARD_LIFECYCLE="$YARD_LIFECYCLE,data_tour=trace,yard_data=trace"
    start_app
    case "$case_name" in
        notes-add)
            data_screen initial 'Data tour' ok '!Note 1 (not done)' '!Note 1 (done)'
            data_click add-first 'Add note'
            data_screen first-note 'Data tour' ok 'Note 1 (not done)'
            data_click add-second 'Add note'
            data_screen two-notes 'Data tour' ok 'Note 1 (not done)' 'Note 2 (not done)'
            data_click mark-done 'Mark done'
            data_screen done 'Data tour' ok "${notes[@]}" '!Note 1 (not done)' '!Note 3 (not done)'
            ;;
        notes-restart|toggle-on)
            data_screen restored 'Data tour' ok "${notes[@]}"
            ;;
        peek-refused)
            data_screen before-peek 'Data tour' ok "${notes[@]}"
            data_click peek-target Peek
            data_screen refused 'Data tour' refused "${notes[@]}"
            ;;
        old-newer)
            data_screen newer 'Data tour' 'data is from a newer version'
            ;;
        toggle-off)
            trace extension-init --field extension=data_tour --message 'turned off' --level INFO
            data_screen off '!Data tour' '!Add note' '!Mark done'
            ;;
        corrupt-file)
            data_screen unavailable 'Data tour' unavailable
            data_click unavailable-add 'Add note'
            trace data-tour-add --message 'request finished' --event-field ok=False
            data_screen still-unavailable 'Data tour' unavailable
            if [[ -e $home/data/data.sqlite-wal || -e $home/data/data.sqlite-shm ]]; then
                printf 'Corrupt database gained a sidecar while YARD was open.\n' >&2
                return 1
            fi
            ;;
        two-processes)
            data_two_processes
            ;;
    esac
    data_quit "$app_pid" "$yard_window"
    app_pid=''
    case "$case_name" in
        old-newer|corrupt-file)
            after=$(data_check hashes "$home")
            printf 'After quit SHA-256\n%s\n' "$after"
            if [[ $before != "$after" ]]; then
                printf 'Database or sidecar changed.\n' >&2
                return 1
            fi
            ;;
    esac
    data_check verify "$home" "$case_name" "$case_dir" "$mode"
}

data_privacy_case() {
    data_check private-logs "$RESULTS"
}

prepare_case() {
    local case_home='' previous=''
    case "$case_name" in
        no-sql-in-logs) run_case "$case_name" data_privacy_case; return ;;
        notes-restart|peek-refused|old-newer|toggle-off) previous=notes-add ;;
        toggle-on) previous=toggle-off ;;
    esac
    if [[ -n $previous ]] && ! grep -qx PASS "$RESULTS/$previous/result.txt"; then
        block_case "$case_name" "The same-home prerequisite $previous did not pass. See its evidence."
        return
    fi
    case "$case_name" in
        corrupt-file|two-processes) ;;
        *) case_home="$RESULTS/data-store-shared/home" ;;
    esac
    run_case "$case_name" data_case
    if [[ -n $case_home ]] && ! data_check archive "$case_home" "$RESULTS/$case_name/home"; then
        printf 'FAIL\nCould not archive the run-specific logs and settings.\n' > "$RESULTS/$case_name/result.txt"
    fi
}
