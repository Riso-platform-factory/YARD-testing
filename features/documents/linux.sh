# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
source "$scripts/tour-case.sh"

doc_checks() {
    "$python" "$feature_root/$slug/checks.py" "$@"
}

doc_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

doc_caption() {
    local image=$1 expected=$2
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image.png"
    "$python" "$scripts/tour-observe.py" "$case_dir/$image.png" "$expected" --pid "$app_pid"
}

doc_drafts_wait() {
    doc_checks drafts-check "$1" "$home" "$sentinel" > "$case_dir/$1-check.txt" 2>&1
}

documents_watch_folder_case() {
    export "$tour_variable=watch"
    local home="$case_dir/home"
    start_app
    trace documents-tour-init
    card initial Documents
    click "Watch the note"
    wait_until 10 doc_caption watch-started "Watching for native events"
    click "Remove the folder"
    wait_until 10 doc_caption folder-removed "Folder removed"
    click "Make the folder again"
    wait_until 10 doc_caption folder-rescan "Rescan"
    click "Change"
    wait_until 10 doc_caption folder-changed "Changed"
    shot final
    doc_checks watch-folder-check "$home"
    tour_spec privacy --home "$home"
}

documents_drafts_case() {
    export "$tour_variable=drafts"
    local home="$case_dir/home"
    local sentinel="yard-draft-runner-check"

    # Launch A: type in draft note, wait for Draft saved, abort.
    start_app
    trace documents-tour-init
    card initial Documents
    wait_until 10 doc_caption launch-a-ready "Edit the note to save a draft."
    timeout 16s "$python" "$feature_root/app-menu-bar/linux-atspi.py" click --pid "$app_pid" --wid "$yard_window" --name "Draft note" >/dev/null
    timeout 5s xdotool key --clearmodifiers ctrl+a
    timeout 5s xdotool type --clearmodifiers -- "$sentinel"
    wait_until 10 doc_caption launch-a-saved "Draft saved"
    if ! wait_until 10 doc_drafts_wait after-a; then
        cat "$case_dir/after-a-check.txt" >&2 || true
        return 1
    fi
    cat "$case_dir/after-a-check.txt"
    cp "$home/logs/lifecycle.jsonl" "$case_dir/launch-a-lifecycle.jsonl"
    cp "$home/logs/yard.log" "$case_dir/launch-a-yard.log"
    click "Abort the app"
    wait_until 15 doc_exited
    local abort_status=0
    wait "$app_pid" || abort_status=$?
    app_pid=''
    if (( abort_status == 0 )); then
        printf 'Expected non-zero exit after Abort the app.\n' >&2
        return 1
    fi
    printf 'Launch A aborted with status %s.\n' "$abort_status"

    # Launch B: same home; Restore, Discard, and typed text must appear; press Discard.
    start_app
    trace documents-tour-init
    card launch-b-initial Documents
    a11y name Restore --pid "$app_pid"
    a11y name Discard --pid "$app_pid"
    wait_until 10 doc_caption launch-b-text "$sentinel"
    if ! wait_until 10 doc_drafts_wait after-b-start; then
        cat "$case_dir/after-b-start-check.txt" >&2 || true
        return 1
    fi
    cat "$case_dir/after-b-start-check.txt"
    shot launch-b-offered
    click "Discard"
    if ! wait_until 10 doc_drafts_wait after-b-discard; then
        cat "$case_dir/after-b-discard-check.txt" >&2 || true
        return 1
    fi
    cat "$case_dir/after-b-discard-check.txt"
    cp "$home/logs/lifecycle.jsonl" "$case_dir/launch-b-lifecycle.jsonl"
    cp "$home/logs/yard.log" "$case_dir/launch-b-yard.log"
    timeout 5s xdotool key --clearmodifiers ctrl+q
    wait_until 15 doc_exited
    wait "$app_pid"
    app_pid=''

    # Launch C: same home; nothing is offered.
    start_app
    trace documents-tour-init
    card launch-c-initial Documents
    wait_until 10 doc_caption launch-c-ready "Edit the note to save a draft."
    a11y absent Restore --pid "$app_pid"
    a11y absent Discard --pid "$app_pid"
    if ! wait_until 10 doc_drafts_wait after-c; then
        cat "$case_dir/after-c-check.txt" >&2 || true
        return 1
    fi
    cat "$case_dir/after-c-check.txt"
    shot final
    cp "$home/logs/lifecycle.jsonl" "$case_dir/launch-c-lifecycle.jsonl"
    cp "$home/logs/yard.log" "$case_dir/launch-c-yard.log"
    timeout 5s xdotool key --clearmodifiers ctrl+q
    wait_until 15 doc_exited
    wait "$app_pid"
    app_pid=''
}

prepare_case() {
    case "$case_name" in
        documents-watch-folder) run_case "$case_name" documents_watch_folder_case ;;
        documents-drafts) run_case "$case_name" documents_drafts_case ;;
        *) run_case "$case_name" tour_case ;;
    esac
}
