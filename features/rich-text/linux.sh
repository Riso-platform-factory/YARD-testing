# shellcheck shell=bash
source "$scripts/tour-case.sh"
tour_native_check() {
    if [[ $case_name == rich-text-links-smoke ]]; then
        wait_until 15 "$python" "$feature_root/rich-text/linux-atspi.py" "$app_pid" "$case_dir/linked-tree.json"
    fi
}
