# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

fc_checks() {
    "$python" "$feature_root/$slug/checks.py" "$@"
}

fc_resize_window() {
    timeout 5s xdotool windowmove "$yard_window" 40 20 || true
    timeout 5s xdotool windowsize --sync "$yard_window" 1100 1000 || true
    timeout 5s xdotool windowactivate --sync "$yard_window" || true
}

fc_case_run() {
    local tour_case=${case_name#forced-colors-}
    local home="$case_dir/home"
    local after=0

    fc_checks write-settings "$home" '{"theme":{"mode":"dark"},"accessibility":{"high_contrast":"system"}}'
    export "$tour_variable=$tour_case"
    start_app
    fc_resize_window

    trace windows-forced-colors-tour-init --field "case=$tour_case"
    if [[ $tour_case == unavailable ]]; then
        trace a11y-apply --field forced_colors=False --field high_contrast=True
        trace color-snapshot --field forced_colors=False
        card initial "Windows forced colors"
        a11y name "Windows forced colors" --pid "$app_pid"
        a11y name "No active palette" --pid "$app_pid"
    else
        trace a11y-apply --field forced_colors=True
        trace color-snapshot --field forced_colors=True
        card initial "Windows forced colors"
        a11y name "Windows forced colors" --pid "$app_pid"
        a11y name "Active system palette" --pid "$app_pid"
    fi

    if [[ $tour_case == transition ]]; then
        after=$(wc -l < "$home/logs/lifecycle.jsonl")
        click Second
        fc_checks wait-step-end "$home" --case transition --step second --after "$after"
        shot step-second

        after=$(wc -l < "$home/logs/lifecycle.jsonl")
        click Duplicate
        fc_checks wait-step-end "$home" --case transition --step duplicate --after "$after"
        shot step-duplicate

        after=$(wc -l < "$home/logs/lifecycle.jsonl")
        click Off
        fc_checks wait-step-end "$home" --case transition --step off --after "$after"
        a11y name "No active palette" --pid "$app_pid"
        shot step-off

        after=$(wc -l < "$home/logs/lifecycle.jsonl")
        click First
        fc_checks wait-step-end "$home" --case transition --step first --after "$after"
        a11y name "Active system palette" --pid "$app_pid"
        shot step-first
    fi

    shot final
    # Stop the app cleanly so full shutdown logs are flushed before verification.
    stop_process "$app_pid"
    app_pid=''
    fc_checks logs "$tour_case" "$home" --os linux
}

prepare_case() { run_case "$case_name" fc_case_run; }
