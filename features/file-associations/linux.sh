# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
files_case() {
    local args=() count=0 ready=1
    local fixture="$case_dir/route-fixture-one.yardnote"
    if [[ $case_name == files-package ]]; then
        if ! (cd "$source_dir" && files_package_tests) >package-checks.log 2>&1; then
            cat package-checks.log
            return 1
        fi
        cat package-checks.log
        [[ $(grep -c 'test result: ok. 1 passed' package-checks.log) == 2 ]]
        return
    fi
    touch "$fixture" route-fixture-two.YARDNOTE route-fixture-other.txt
    mkdir route-fixture-folder
    unset "$tour_variable"
    case "$case_name" in
        files-single|files-unclaimed) args=("$fixture"); count=1 ;;
        files-flag) args=(--flag "$fixture"); count=1 ;;
        files-mixed)
            args=("$fixture" "$case_dir/route-fixture-two.YARDNOTE" "$case_dir/route-fixture-other.txt" "$case_dir/route-fixture-folder")
            count=2; ready=4 ;;
        files-forward) count=1 ;;
    esac
    if [[ $case_name != files-inactive && $case_name != files-unclaimed ]]; then
        export "$tour_variable=on"
    fi
    start_app "${args[@]}"
    if [[ $case_name == files-forward ]]; then
        (cd "$source_dir" && timeout 15s "$CARGO_TARGET_DIR/debug/yard" dev "$fixture") >second-stdout.log 2>second-stderr.log
        trace instance-request --message received --event-field paths=1 --event-field urls=0
    fi
    case "$case_name" in
        files-inactive|files-unclaimed)
            if [[ $case_name == files-unclaimed ]]; then
                trace file-open --level INFO --message refused --event-field 'reason=no handler'
            fi
            a11y absent 'Opened 1 file(s)' --pid "$app_pid"
            ;;
        *)
            a11y name "Opened $count file(s)" --pid "$app_pid"
            shot delivered
            trace file-handler-register --field extension=file_open_tour
            if [[ $case_name != files-forward ]]; then trace files-ready --field "count=$ready"; fi
            trace file-open --field extension=yardnote --message routed --minimum "$count"
            trace files-deliver --field handler=file_open_tour --field "count=$count" --message delivered
            trace file-open-tour-batch --field "count=$count"
            if [[ $case_name == files-mixed ]]; then
                trace file-open --level INFO --message refused --event-field 'reason=no handler'
                trace file-open --level INFO --message refused --event-field 'reason=no extension'
            fi
            ;;
    esac
    timeout 5s xdotool key --clearmodifiers ctrl+q
    wait_until 15 files_exited
    wait "$app_pid"
    app_pid=''
    "$python" "$feature_root/file-associations/checks.py" "$case_name" "$YARD_HOME"
}
files_package_tests() {
    local failed=() code
    local command=(cargo test --locked -p xtask --test bundle_linux
        file_types_are_listed_in_the_desktop_entry_and_mime_package -- --exact)
    if timeout 1800s "${command[@]}"; then :; else
        code=$?
        failed+=("FAIL (exit $code): ${command[*]}")
    fi
    command=(cargo test --locked -p xtask --test bundle_linux_install
        mime_package_is_installed_and_removed_on_upgrade_without_types -- --exact)
    if timeout 1800s "${command[@]}"; then :; else
        code=$?
        failed+=("FAIL (exit $code): ${command[*]}")
    fi
    if (( ${#failed[@]} )); then
        printf '%s\n' "${failed[@]}"
        return 1
    fi
}
files_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

prepare_case() {
    if [[ $case_name == files-installed ]]; then
        block_case "$case_name" "Live desktop registration and default-app opening require an installed review bundle. The package-generator and direct launch cases cover their own evidence."
    else
        run_case "$case_name" files_case
    fi
}
