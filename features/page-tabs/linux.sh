# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
page_tabs_process_gone() { ! kill -0 "$1" 2>/dev/null; }

page_tabs_observe() {
    "$python" "$feature_root/page-tabs/checks.py" observe "$app_pid" "$case_dir/$page_tabs_locale-$1-atspi.json" "$1" "$page_tabs_locale"
}

page_tabs_case() {
    local page_tabs_locale=en home="$case_dir/home"
    export "$tour_variable=1"
    "$python" "$feature_root/i18n/checks.py" seed "$home" en
    start_app
    trace a11y-tour-init
    page_tabs_observe root
    a11y select Name --pid "$app_pid"
    a11y focused Name --pid "$app_pid"
    if [[ $case_name == page-tabs-root ]]; then
        timeout 5s xdotool key --clearmodifiers ctrl+w
        page_tabs_observe tour-closed
        timeout 5s xdotool key --clearmodifiers ctrl+w
        trace page-close --message refused --level INFO --event-field 'reason=the root cannot be closed'
        page_tabs_observe tour-closed
    else
        timeout 5s xdotool key --clearmodifiers ctrl+comma
        page_tabs_observe settings
        timeout 5s xdotool key --clearmodifiers Escape
        page_tabs_observe escaped
        timeout 5s xdotool key --clearmodifiers ctrl+shift+Tab
        page_tabs_observe root-open
        timeout 5s xdotool key --clearmodifiers ctrl+Tab
        page_tabs_observe settings
        timeout 5s xdotool key --clearmodifiers ctrl+shift+Tab
        page_tabs_observe root-open
        timeout 5s xdotool key --clearmodifiers ctrl+Tab
        page_tabs_observe settings
        timeout 5s xdotool key --clearmodifiers ctrl+w
        page_tabs_observe returned
    fi
    if [[ $case_name == page-tabs-a11y ]]; then
        "$python" "$feature_root/i18n/checks.py" seed "$home" vi
        page_tabs_locale=vi
        page_tabs_observe root
        timeout 5s xdotool key --clearmodifiers ctrl+comma
        page_tabs_observe settings
        timeout 5s xdotool key --clearmodifiers ctrl+w
        page_tabs_observe returned
        "$python" "$feature_root/i18n/checks.py" seed "$home" en
        page_tabs_locale=en
        page_tabs_observe returned
    fi
    if [[ $case_name == page-tabs-trace ]]; then
        timeout 5s xdotool key --clearmodifiers ctrl+w
        page_tabs_observe tour-closed
        timeout 5s xdotool key --clearmodifiers ctrl+w
        trace page-close --message refused --level INFO --event-field 'reason=the root cannot be closed'
        page_tabs_observe tour-closed
    fi
    shot final
    timeout 5s xdotool key --clearmodifiers ctrl+shift+w
    wait_until 10 page_tabs_process_gone "$app_pid"
    app_pid=''
    if [[ $case_name == page-tabs-trace ]]; then
        "$python" "$feature_root/page-tabs/checks.py" trace "$case_dir"
    fi
}
prepare_case() { run_case "$case_name" page_tabs_case; }

