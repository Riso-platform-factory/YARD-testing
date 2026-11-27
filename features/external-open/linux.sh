# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
external_check() {
    "$python" "$feature_root/external-open/checks.py" "$@"
}

external_screen() {
    local image=$1
    shift
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image.png" &&
        external_check screen tesseract "$case_dir/$image.png" "$@"
}

external_find_button() {
    local image=$1 label=$2 point
    for _ in {1..20}; do
        if point=$(external_screen "$image" "$label" 2>/dev/null); then
            printf '%s\n' "$point"
            return
        fi
        timeout 5s xdotool mousemove --window "$yard_window" 65 200 click --repeat 2 5
        sleep 0.2
    done
    printf 'Could not find visible button %s\n' "$label" >&2
    return 1
}

external_observed() {
    external_check linux "$case_name" "$samples" "$EXTERNAL_OPEN_ARGV" "$case_dir/dbus.log"
}

external_case() {
    local samples link_created=true number=0 label expected point x y rows portal_start
    export "$tour_variable=1"
    TMPDIR=$(mktemp -d "$desktop_dir/external-open.XXXXXXXX")
    export TMPDIR
    export EXTERNAL_OPEN_ARGV="$case_dir/xdg-open.argv"
    mkdir opener
    install -m 755 "$feature_root/external-open/xdg-open" opener/xdg-open
    : > "$EXTERNAL_OPEN_ARGV"
    portal_start=$(wc -l < "$RESULTS/portal.log")
    monitor "type='method_call',interface='org.freedesktop.portal.OpenURI'" \
        "type='method_call',interface='org.freedesktop.FileManager1'" \
        "type='signal',interface='org.freedesktop.portal.Request'"
    # Keep this override local to the app and its subprocesses.
    PATH="$case_dir/opener:$PATH" start_app
    trace external-open-tour-init --message 'placed the external open tour card' --level DEBUG
    samples="$TMPDIR/yard-external-open-tour-$app_pid-0"
    test -f "$samples/sample.txt"
    if [[ $case_name == refused-paths ]]; then
        link_created=$(external_check link "$YARD_HOME")
        printf 'Tour link_created=%s\n' "$link_created"
        [[ $link_created == true ]]
    fi
    rows=$(external_check case "$case_name")
    while IFS='|' read -r label expected; do
        number=$((number + 1))
        point=$(external_find_button "$number-button" "$label")
        read -r x y <<< "$point"
        timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
        external_check trace "$YARD_HOME" "$case_name" "$number" "$link_created"
        wait_until 8 external_screen "$number-result" "$label" "$expected"
    done <<< "$rows"
    if [[ $case_name == refused-* || $case_name == reveal-* ]]; then
        # Let asynchronous hand-offs, including any portal fallback, settle.
        sleep 2
    fi
    tail -n "+$((portal_start + 1))" "$RESULTS/portal.log" > portal.log
    if [[ -s portal.log ]]; then
        printf 'Frame portal log for this case:\n'
        cat portal.log
    fi
    if [[ $case_name == refused-* || $case_name == reveal-* ]]; then
        external_observed
    else
        wait_until 10 external_observed
    fi
    shot desktop
}

prepare_case() {
    if [[ $case_name != privacy ]]; then
        run_case "$case_name" external_case
        if [[ $(head -n 1 "$RESULTS/$case_name/result.txt") == PASS ]]; then
            local observation
            observation=$(awk '/^xdg-open |^XDG OpenDirectory |^No xdg-open / { line=$0 } END { print line }' \
                "$RESULTS/$case_name/checks.txt")
            printf 'PASS\n%s See checks.txt for card and trace evidence.\n' "$observation" > "$RESULTS/$case_name/result.txt"
        fi
    fi
}
