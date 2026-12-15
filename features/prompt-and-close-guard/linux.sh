# shellcheck shell=bash
feature_build_script="$feature_root/$slug/build.py"

prompt_closed() { ! xdotool search --onlyvisible --pid "$app_pid" >/dev/null 2>&1; }
prompt_exited() { ! kill -0 "$app_pid" 2>/dev/null; }
prompt_archive() {
    mkdir -p "$case_dir/home"
    cp -a "$case_home/." "$case_dir/home/"
    rm -rf -- "$case_home"
}
prompt_draft_ocr() {
    local image=$1
    shift
    "$python" "$feature_root/$slug/draft_ocr.py" "$yard_window" "$case_dir/$image.png" "$@"
}
prompt_case() {
    local helper="$feature_root/$slug/checks.py"
    # Short home avoids Unix socket pathname limits. Only archive real output.
    case_home=$(mktemp -d /tmp/yard-prompt.XXXXXXXX)
    trap 'cleanup_case; prompt_archive' EXIT
    export TMPDIR="$case_dir/temp"
    mkdir -p "$TMPDIR"
    if [[ $case_name == prompt-draft-* ]]; then
        local yard_binary=pocket_tasks yard_no_dev=yes
        export POCKET_TASKS_HOME="$case_home"
        export POCKET_TASKS_LIFECYCLE='info,yard_shell=debug,yard_ui=debug,pocket_tasks_extension=debug'
        unset PRINTING_TOUR
        start_app
        trace pocket-tasks-load --message 'loaded tasks' --level DEBUG
        a11y select 'New task' --pid "$app_pid"
        timeout 5s xdotool type --clearmodifiers -- 'runner draft 81'
        # YARD#25: Linux text inputs expose no AT-SPI text interface; verify the draft via OCR.
        printf 'YARD#25 prevents AT-SPI text verification on Linux; reading draft via OCR instead.\n' | tee "$case_dir/known-yard-25.txt"
        prompt_draft_ocr draft-typed 'runner draft 81' --phrase
        timeout 5s xdotool key --clearmodifiers alt+F4
        a11y name 'Keep Draft' --pid "$app_pid"
        a11y name Discard --pid "$app_pid"
        shot draft-prompt
        # No focus movement between opening the prompt and pressing Return.
        timeout 5s xdotool key --clearmodifiers Return
        a11y absent 'Keep Draft' --pid "$app_pid"
        trace window-close-request --field intent=CloseWindow --message cancelled --level INFO --event-field extension=tasks
        kill -0 "$app_pid"
        xdotool getwindowname "$yard_window" >/dev/null
        # YARD#25 prevents AT-SPI text verification on Linux; re-verify the kept draft via OCR.
        prompt_draft_ocr draft-kept 'runner draft 81' --phrase
        timeout 5s xdotool key --clearmodifiers alt+F4
        a11y name 'Keep Draft' --pid "$app_pid"
        click Discard
        wait_until 15 prompt_closed
        # Tray residency is allowed; stop only after observing the window close.
        stop_process "$app_pid"
        app_pid=''
    else
        export PRINTING_TOUR=quit
        start_app
        trace printing-tour-init
        click 'Export a long document'
        trace job-submit
        trace job-run
        timeout 5s xdotool key --clearmodifiers ctrl+q
        a11y name 'Cancel Jobs and Quit' --pid "$app_pid"
        a11y name 'Wait and Quit' --pid "$app_pid"
        shot jobs-prompt
        case "$case_name" in
            *cancel) click 'Cancel Jobs and Quit' ;;
            *wait) click 'Wait and Quit' ;;
            *keep)
                click 'Keep Open'
                trace app-quit --message cancelled --level INFO
                trace pdf-export --message 'export finished' --level DEBUG --event-field result=saved
                a11y name 'Saved, 9 pages' --pid "$app_pid"
                shot saved
                kill -0 "$app_pid"
                timeout 5s xdotool key --clearmodifiers ctrl+q
                ;;
        esac
        wait_until 25 prompt_exited
        wait "$app_pid"
        app_pid=''
    fi
    "$python" "$helper" "$case_name" "$case_home" "$case_dir/temp" linux
}
prepare_case() { run_case "$case_name" prompt_case; }
