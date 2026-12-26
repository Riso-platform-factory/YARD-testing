# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
settings_groups_gone() { ! kill -0 "$1" 2>/dev/null; }
settings_groups_case() {
    local home="$case_dir/home"
    export "$tour_variable=1"
    "$python" "$feature_root/i18n/checks.py" seed "$home" en
    # Pin a dark palette for the before/after dimming comparison.
    "$python" "$feature_root/theme-color-registry/checks.py" write-settings "$home" '{"language":{"locale":"en"},"theme":{"mode":"dark"}}'
    local locale=en
    if [[ $case_name == settings-groups-shortcuts-vi ]]; then
        locale=vi
        "$python" "$feature_root/i18n/checks.py" seed "$home" "$locale"
    fi
    start_app
    trace a11y-tour-init
    timeout 5s xdotool key --clearmodifiers ctrl+comma
    local driver_status=0
    if "$python" "$feature_root/settings-groups/linux-atspi.py" "$app_pid" "$case_dir" "$case_name" "$locale"; then
        driver_status=0
    else
        driver_status=$?
    fi
    if (( driver_status != 0 && driver_status != 77 )); then
        return "$driver_status"
    fi
    if [[ $case_name == settings-groups-keyboard-a11y ]]; then
        "$python" "$feature_root/i18n/checks.py" seed "$home" vi
        timeout 5s xdotool key --clearmodifiers ctrl+comma
        "$python" "$feature_root/settings-groups/linux-atspi.py" "$app_pid" "$case_dir" "$case_name" vi
    fi
    "$python" "$feature_root/i18n/checks.py" seed "$home" en
    timeout 5s xdotool key --clearmodifiers ctrl+shift+w
    wait_until 10 settings_groups_gone "$app_pid"
    app_pid=''
    if [[ $case_name == settings-groups-trace ]]; then
        "$python" "$feature_root/settings-groups/checks.py" trace "$case_dir"
    fi
    if (( driver_status == 77 )); then
        printf 'Known issue YARD#85: AT-SPI Advanced exposes no Expandable/Expanded state (https://github.com/Riso-platform-factory/YARD/issues/85). Keyboard reach and Advanced field expand/collapse visibility were verified.\n'
        return 77
    fi
}
prepare_case() { run_case "$case_name" settings_groups_case; }
