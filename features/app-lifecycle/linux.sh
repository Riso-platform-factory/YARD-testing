# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
lifecycle_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

lifecycle_windowless() {
    kill -0 "$app_pid" 2>/dev/null && ! find_window
}

lifecycle_case() {
    local policy=PlatformDefault
    unset "$tour_variable"
    case "$case_name" in
        lifecycle-quit) export "$tour_variable=quit"; policy=Quit ;;
        lifecycle-keep-alive) export "$tour_variable=keep-alive" ;;
    esac
    start_app
    case "$case_name" in
        lifecycle-quit) trace last-window-policy-set --field policy=Quit ;;
        lifecycle-keep-alive) trace keep-alive-set --field extension=lifecycle_tour --field keep_alive=True ;;
    esac
    shot before-close
    timeout 5s xdotool key --clearmodifiers alt+F4
    if [[ $case_name == lifecycle-keep-alive ]]; then
        trace last-window-closed --field "policy=$policy" --field keep_alive=True --message 'staying alive'
        wait_until 10 lifecycle_windowless
        shot windowless
        (cd "$source_dir" && timeout 15s "$CARGO_TARGET_DIR/debug/yard" dev) >second-stdout.log 2>second-stderr.log
        trace instance-request --message received --event-field paths=0 --event-field urls=0
        trace app-reopen --field windows=0 --message 'restoring last window'
        wait_until 15 find_window
        timeout 5s xdotool windowactivate --sync "$yard_window"
        shot restored
        timeout 5s xdotool key --clearmodifiers ctrl+q
    else
        trace last-window-closed --field "policy=$policy" --field keep_alive=False --message quitting
    fi
    wait_until 15 lifecycle_exited
    wait "$app_pid"
    app_pid=''
    printf 'Observed clean exit of the original YARD process.\n'
}

prepare_case() {
    if [[ $case_name == lifecycle-dock-* ]]; then
        block_case "$case_name" "This PlatformDefault/Dock sequence is specific to macOS. Linux PlatformDefault exits when its last window closes."
    else
        run_case "$case_name" lifecycle_case
    fi
}
