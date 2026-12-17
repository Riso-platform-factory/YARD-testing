# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
settings_groups_gone() { ! kill -0 "$1" 2>/dev/null; }
settings_groups_case() (
    local home="$case_dir/home"
    trap '"$python" "$feature_root/i18n/checks.py" seed "$home" en; if [[ -n ${app_pid:-} ]] && kill -0 "$app_pid" 2>/dev/null; then timeout 5s xdotool key --clearmodifiers ctrl+shift+w; fi' EXIT
    export "$tour_variable=1"
    "$python" "$feature_root/i18n/checks.py" seed "$home" en
    # Pin a dark palette for the before/after dimming comparison.
    "$python" "$feature_root/theme-color-registry/checks.py" write-settings "$home" '{"language":{"locale":"en"},"theme":{"mode":"dark"}}'
    start_app
    trace a11y-tour-init
    timeout 5s xdotool key --clearmodifiers ctrl+comma
    "$python" "$feature_root/settings-groups/linux-atspi.py" "$app_pid" "$case_dir" "$case_name" en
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
)
prepare_case() { run_case "$case_name" settings_groups_case; }
