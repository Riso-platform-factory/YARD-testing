# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
source "$scripts/tour-case.sh"

tour_native_check() {
    case "$case_name" in
        websocket-post-smoke)
            "$python" "$feature_root/websocket/checks.py" post-trace "$case_dir/home"
            ;;
        websocket-limits-smoke)
            "$python" "$feature_root/websocket/checks.py" limits-trace "$case_dir/home"
            ;;
    esac
}
