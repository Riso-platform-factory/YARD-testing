# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
settings_page_observe() {
    "$python" "$feature_root/settings-page/linux-a11y.py" "$app_pid" "$1" "$case_dir/$1-atspi.json" 'Search settings' "${@:2}"
}

settings_page_case() {
    export "$tour_variable=1" SETTINGS_EDITOR_TOUR=1
    start_app
    trace a11y-tour-init
    trace settings-editor-tour
    card previous Accessibility
    a11y select Name --pid "$app_pid"
    a11y focused Name --pid "$app_pid"
    timeout 5s xdotool key --clearmodifiers ctrl+comma
    trace settings-editor-open --message opened
    trace page-open --field page=settings_editor.settings
    settings_page_observe open
    card page 'Search settings'
    case "$case_name" in
        settings-page-search)
            timeout 5s xdotool type --clearmodifiers 'page_size'
            settings_page_observe filtered page_size
            shot filtered
            timeout 5s xdotool key --clearmodifiers ctrl+a
            timeout 5s xdotool type --clearmodifiers zzzyardsettingsnomatchzzz
            settings_page_observe empty zzzyardsettingsnomatchzzz
            card empty 'No settings match'
            ;;
        settings-page-escape)
            timeout 5s xdotool key --clearmodifiers Escape
            trace page-close --field page=settings_editor.settings
            settings_page_observe closed
            card returned Accessibility
            ;;
    esac
    shot final
    "$python" "$scripts/tour-case.py" "$feature_root/$slug/feature.json" "$case_name" privacy --home "$case_dir/home"
}

prepare_case() { run_case "$case_name" settings_page_case; }
