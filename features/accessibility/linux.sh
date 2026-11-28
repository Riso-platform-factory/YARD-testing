# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

accessibility_case() {
    local driver="$feature_root/accessibility/linux-atspi.py"
    local checks="$feature_root/accessibility/checks.py"
    export "$tour_variable=1"
    start_app
    timeout 55s "$python" "$driver" "$app_pid" "$case_name"
    case "$case_name" in
        set-value)
            trace text-input-set-value --field "length=$("$python" "$checks" sample-length)" --message set
            ;;
        dump-and-errors)
            click 'Dump tree'
            trace a11y-tour-dump --message 'wrote tree'
            "$python" "$checks" dump "$YARD_HOME/logs/a11y-tree.json"
            ;;
    esac
}

prepare_case() {
    run_case "$case_name" accessibility_case
}
