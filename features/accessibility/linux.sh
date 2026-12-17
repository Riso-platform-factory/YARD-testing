# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

accessibility_case() {
    local driver="$feature_root/accessibility/linux-atspi.py"
    local checks="$feature_root/accessibility/checks.py"
    export "$tour_variable=1"
    start_app
    trace a11y-tour-init
    timeout 55s "$python" "$driver" "$app_pid" "$case_name"
    case "$case_name" in
        text-editable)
            card text "$("$python" -c 'import json; print(json.load(open("text-editable-result.json"))["final_text"])')"
            ;;
        set-value)
            local set_value_verified
            set_value_verified=$("$python" -c 'import json; print(json.load(open("set-value-result.json"))["set_value_verified"])')
            if [[ $set_value_verified == True ]]; then
                trace text-input-set-value --field "length=$("$python" "$checks" sample-length)" --message set
            fi
            ;;
        dump-and-errors)
            click 'Dump tree'
            trace a11y-tour-dump --message 'wrote tree'
            "$python" "$checks" dump "$YARD_HOME/logs/a11y-tree.json"
            ;;
    esac
    shot final
    if [[ $case_name == text-editable ]]; then
        "$python" "$scripts/tour-case.py" "$feature_root/$slug/feature.json" "$case_name" privacy --home "$case_dir/home"
    fi
}

prepare_case() {
    if [[ $case_name == text-editable ]]; then
        run_case "$case_name" accessibility_case accessibility_xvfb_case
    else
        run_case "$case_name" accessibility_case
    fi
}

# run_case starts this wrapper in a fresh dbus-run-session, with its own AT-SPI bus.
accessibility_xvfb_case() (
    set -Eeuo pipefail
    export DISPLAY=:98
    Xvfb "$DISPLAY" -screen 0 1920x1080x24 -nolisten tcp > "$case_dir/xvfb.log" 2>&1 &
    local xvfb_pid=$! wm_pid=''
    trap 'stop_process "$wm_pid"; stop_process "$xvfb_pid"' EXIT
    xvfb_ready() { xdpyinfo >/dev/null 2>&1; }
    wait_until 15 xvfb_ready
    dbus-update-activation-environment DISPLAY
    xfwm4 --compositor=off --replace > "$case_dir/xfwm4.log" 2>&1 &
    wm_pid=$!
    xvfb_wm_ready() { xprop -root _NET_SUPPORTING_WM_CHECK | grep -q 'window id'; }
    wait_until 15 xvfb_wm_ready
    configure_accessibility > "$case_dir/atspi-bus.log" 2>&1
    case_body "$1"
)
