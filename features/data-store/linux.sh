# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
data_check() {
    "$python" "$feature_root/data-store/checks.py" "$@"
}

data_capture() {
    local name=$1 label pid=$app_pid
    local -a note_labels=()
    shift
    if [[ -n $other_pid ]] && [[ $(xdotool getwindowpid "$yard_window") == "$other_pid" ]]; then pid=$other_pid; fi
    for label in "$@"; do
        if [[ $label =~ ^!?Note\ [0-9] ]]; then
            note_labels+=("$label")
        elif [[ $label == '!'* ]]; then
            a11y absent "${label:1}" --pid "$pid" || return
        else
            a11y name "$label" --pid "$pid" || return
        fi
    done
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$name.png" || return
    if (( ${#note_labels[@]} )); then
        data_check screen tesseract "$case_dir/$name.png" "${note_labels[@]}" >/dev/null || return
        for label in "${note_labels[@]}"; do
            if [[ $label == '!'* ]]; then
                a11y absent "${label:1}" --pid "$pid" || return
            elif ! a11y name "$label" --pid "$pid" --timeout 0.4 >/dev/null 2>&1; then
                data_check record-note "$case_dir" missing drawn || return
            fi
        done
    fi
}

data_screen() {
    local name=$1
    shift
    timeout 5s xdotool windowactivate --sync "$yard_window"
    wait_until 12 data_capture "$name" "$@" || return
    if [[ -n ${data_after_image:-} ]]; then
        cp "$case_dir/$name.png" "$case_dir/$data_after_image.png"
        data_after_image=''
    fi
    printf '%s.png: native tree verified %s\n' "$name" "$*"
}

data_click() {
    local name=$1 label=$2 pid=$app_pid action count home=${case_home:-$case_dir/home}
    if [[ -n $other_pid ]] && [[ $(xdotool getwindowpid "$yard_window") == "$other_pid" ]]; then pid=$other_pid; fi
    case "$label" in
        'Add note') action=add ;;
        'Mark done') action=done ;;
        Peek) action=peek ;;
        *) return 1 ;;
    esac
    count=$(data_check request-count "$home" "$action")
    timeout 5s xdotool windowactivate --sync "$yard_window"
    a11y invoke "$label" --pid "$pid" || return
    trace "data-tour-$action" --message 'request finished' --minimum "$((count + 1))" || return
    # Save the action image from the next verified, drawn state.
    data_after_image=$name
    printf 'AT-SPI invoked %s in window %s\n' "$label" "$yard_window"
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
    data_screen first-ready 'Database actions' ok '!Note 1 (not done)'
    (cd "$source_dir" && exec "$CARGO_TARGET_DIR/debug/yard" dev) >second-stdout.log 2>second-stderr.log &
    other_pid=$!
    wait_until 25 data_second_ready
    if [[ -z $second_window ]]; then
        wait "$other_pid"
        other_pid=''
        trace instance-request --message received --event-field urls=0
        data_screen first-after-handoff 'Database actions' ok
        data_click first-add 'Add note'
        data_screen first-note 'Database actions' ok "${first_note[@]}"
        mode=forwarded
        printf 'Second launch handed over to the first and exited successfully.\n'
        return
    fi

    mode=concurrent
    yard_window=$second_window
    data_screen second-ready 'Database actions' ok
    yard_window=$first_window
    data_click first-add 'Add note'
    data_screen first-note 'Database actions' ok "${first_note[@]}" '!Note 2 (not done)'
    yard_window=$second_window
    data_click second-add 'Add note'
    data_screen second-notes 'Database actions' ok "${first_note[@]}" "${second_note[@]}"
    yard_window=$first_window
    data_click first-add-again 'Add note'
    data_screen first-notes 'Database actions' ok "${first_note[@]}" "${second_note[@]}" 'Note 3 (not done)'
    data_quit "$other_pid" "$second_window"
    other_pid=''
    printf 'Both windows observed notes written by the other process.\n'
}

data_case() {
    local home=${case_home:-$case_dir/home} tour=on mode=single before after comparison=hashes
    local -a notes=('Note 1 (done)' 'Note 2 (not done)')
    rm -f "$case_dir/native-notes-missing" "$case_dir/notes-verified.json"
    data_after_image=''
    data_check prepare "$home" "$case_name"
    if [[ $case_name == old-newer ]]; then comparison=logical; fi
    case "$case_name" in
        old-newer|corrupt-file|unreadable-recovery)
            before=$(data_check "$comparison" "$home")
            printf 'Before start %s SHA-256\n%s\n' "$comparison" "$before"
            ;;
    esac
    if [[ $case_name == unreadable-recovery ]]; then
        chmod 000 "$home/data/data.sqlite"
        data_check unreadable "$home"
    fi
    case "$case_name" in
        old-newer) tour=old ;;
        peek-refused) tour=peek ;;
    esac
    export "$tour_variable=$tour"
    export YARD_LIFECYCLE="$YARD_LIFECYCLE,data_tour=trace,yard_data=trace"
    start_app
    case "$case_name" in
        notes-add)
            data_screen initial 'Database actions' ok '!Note 1 (not done)' '!Note 1 (done)'
            data_click add-first 'Add note'
            data_screen first-note 'Database actions' ok 'Note 1 (not done)'
            data_click add-second 'Add note'
            data_screen two-notes 'Database actions' ok 'Note 1 (not done)' 'Note 2 (not done)'
            data_click mark-done 'Mark done'
            data_screen done 'Database actions' ok "${notes[@]}" '!Note 1 (not done)' '!Note 3 (not done)'
            ;;
        notes-restart|toggle-on)
            data_screen restored 'Database actions' ok "${notes[@]}"
            ;;
        peek-refused)
            data_screen before-peek 'Database actions' ok "${notes[@]}"
            data_click peek-target Peek
            data_screen refused 'Database actions' refused "${notes[@]}"
            ;;
        old-newer)
            data_screen newer 'Database actions' 'data is from a newer version'
            ;;
        toggle-off)
            trace extension-init --field extension=data_tour --message 'turned off' --level INFO
            data_screen off '!Database actions' '!Add note' '!Mark done'
            ;;
        corrupt-file)
            data_screen unavailable 'Database actions' unavailable
            data_click unavailable-add 'Add note'
            trace data-tour-add --message 'request finished' --event-field ok=False
            data_screen unavailable-first-result 'Database actions' unavailable
            # Beyond the transient retry interval, a corrupt file must still
            # be retired rather than opened or logged again.
            sleep 1.1
            data_click unavailable-add-again 'Add note'
            trace data-tour-add --message 'request finished' --event-field ok=False --minimum 2
            data_screen still-unavailable 'Database actions' unavailable
            if [[ -e $home/data/data.sqlite-wal || -e $home/data/data.sqlite-shm ]]; then
                printf 'Corrupt database gained a sidecar while YARD was open.\n' >&2
                return 1
            fi
            ;;
        unreadable-recovery)
            data_screen unreadable 'Database actions' unavailable '!Note 1 (not done)'
            trace data-tour-load --message 'request finished' --event-field ok=False
            chmod 600 "$home/data/data.sqlite"
            after=$(data_check "$comparison" "$home")
            if [[ $before != "$after" ]]; then
                printf 'The unavailable request changed the database or its sidecars.\n' >&2
                return 1
            fi
            # Wait out the connection's documented one-second retry limit.
            sleep 1.1
            data_click recovered-add 'Add note'
            trace data-tour-add --message 'request finished' --event-field ok=True
            data_screen recovered 'Database actions' ok 'Note 1 (not done)' '!Note 2 (not done)'
            printf 'The same process recovered, migrated, wrote and read after access was restored.\n'
            ;;
        two-processes)
            data_two_processes
            ;;
    esac
    data_quit "$app_pid" "$yard_window"
    app_pid=''
    case "$case_name" in
        old-newer|corrupt-file)
            after=$(data_check "$comparison" "$home")
            printf 'After quit %s SHA-256\n%s\n' "$comparison" "$after"
            if [[ $before != "$after" ]]; then
                printf 'Database comparison (%s) changed.\n' "$comparison" >&2
                return 1
            fi
            ;;
    esac
    data_check verify "$home" "$case_name" "$case_dir" "$mode" || return
    data_check known-notes "$case_dir"
}

data_privacy_case() {
    data_check private-logs "$RESULTS"
}

data_permission_case() {
    # Restore access even on failure, after the frame has closed the app.
    trap 'cleanup_case; chmod u+rw "$case_dir/home/data/data.sqlite"' EXIT
    data_case
}

prepare_case() {
    local case_home='' previous=''
    case "$case_name" in
        no-sql-in-logs) run_case "$case_name" data_privacy_case; return ;;
        unreadable-recovery) run_case "$case_name" data_permission_case; return ;;
        notes-restart|peek-refused|old-newer|toggle-off) previous=notes-add ;;
        toggle-on) previous=toggle-off ;;
    esac
    if [[ -n $previous ]] && ! data_check prerequisite "$RESULTS/$previous"; then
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
