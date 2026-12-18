# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

settings_check() {
    "$python" "$feature_root/settings-ui/checks.py" "$1" "${case_home:-$case_dir/home}" "${@:2}"
}

settings_target() {
    local role=${2:-}
    if [[ -n $role ]]; then
        a11y select "$1" --pid "$app_pid" --role "$role"
    else
        a11y select "$1" --pid "$app_pid"
    fi
    printf 'Clicked AT-SPI control %s\n' "$1"
}

settings_recognize() {
    local image=$1
    shift
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image.png" || return
    "$python" "$scripts/results.py" ocr tesseract "$case_dir/$image.png" "$@" --phrase && return
    timeout 6s convert "$case_dir/$image.png" -colorspace gray -level 25%,90% "$case_dir/$image-contrast.png" &&
        "$python" "$scripts/results.py" ocr tesseract "$case_dir/$image-contrast.png" "$@" --phrase
}

settings_focus_is() {
    local observed
    observed=$(a11y current-focus '' --pid "$app_pid" --timeout 1) || return
    printf 'AT-SPI focus after closing Sort: %s\n' "$observed"
    [[ $observed == "$1" ]]
}

settings_key() {
    timeout 5s xdotool key --clearmodifiers "$@"
}

settings_input() {
    settings_target "$1" entry
    settings_key ctrl+a BackSpace
    if [[ -n $2 ]]; then timeout 5s xdotool type --clearmodifiers "$2"; fi
    if [[ ${3:-} != blur ]]; then settings_key Return; fi
}

settings_change() {
    trace settings-editor-change --field "section=${2:-settings_editor_tour}" --field "field=$1"
    trace settings-write --field "section=${2:-settings_editor_tour}" --field "field=$1" --message written
}

settings_case() {
    case "$case_name" in
        settings-invalid-number|settings-reset) settings_check seed page ;;
        settings-completion) settings_check seed schema ;;
        settings-builtins) settings_check seed theme ;;
    esac
    export "$tour_variable=1"
    start_app
    trace settings-describe --field section=settings_editor_tour
    trace settings-schema-write --message written
    if [[ $case_name == settings-schema ]]; then
        settings_check schema
        return
    fi

    settings_key ctrl+comma
    trace settings-editor-open --message opened
    "$python" "$feature_root/settings-page/linux-a11y.py" "$app_pid" open "$case_dir/settings-open-atspi.json"
    if [[ $case_name != settings-builtins ]]; then
        settings_target 'Settings editor tour' 'list item'
    fi
    local field label previous_focus
    case "$case_name" in
        settings-open)
            card editor 'Settings' 'Preview' 'Page size'
            ;;
        settings-edit)
            settings_target Preview 'toggle button'
            settings_target Sort 'combo box'
            settings_target date 'check menu item'
            settings_input 'Page size' 25
            settings_input Greeting Runner-fixture-greeting blur
            settings_target 'Page size' entry
            for field in preview sort page_size greeting; do settings_change "$field"; done
            wait_until 5 settings_check edits
            for label in Preview Sort 'Page size' Greeting; do
                a11y name "Reset $label" --pid "$app_pid" --role 'push button'
            done
            wait_until 8 settings_recognize modified 'Preview Modified Reset' 'Sort Modified Reset' 'Page size Modified Reset' 'Greeting Modified Reset'
            ;;
        settings-sort-keys)
            settings_target Sort 'combo box'
            a11y name date --pid "$app_pid" --role 'check menu item'
            sleep 0.2
            settings_key Down Return
            settings_change sort
            wait_until 5 settings_check sort
            a11y absent name --pid "$app_pid"
            wait_until 8 settings_recognize sort-saved date
            # The popover remembers the focus when it opens on mouse-up.
            # The control processing mouse-down may already have changed focus.
            a11y select Sort --pid "$app_pid" --role 'combo box' --press-only
            if ! previous_focus=$(a11y current-focus '' --pid "$app_pid"); then
                timeout 5s xdotool mouseup 1
                return 1
            fi
            printf 'AT-SPI focus before opening Sort: %s\n' "$previous_focus"
            timeout 5s xdotool mouseup 1
            a11y name name --pid "$app_pid" --role 'check menu item'
            sleep 0.2
            settings_key Escape
            a11y absent name --pid "$app_pid"
            wait_until 5 settings_focus_is "$previous_focus"
            wait_until 8 settings_recognize sort-closed date
            settings_check sort
            ;;
        settings-invalid-number)
            settings_input 'Page size' 0
            trace settings-editor-change --field section=settings_editor_tour --field field=page_size --level INFO --message refused
            wait_until 8 settings_recognize refused 'Enter a number of at least 1.'
            settings_check page
            ;;
        settings-reset)
            settings_target 'Reset Page size' 'push button'
            trace settings-reset --field section=settings_editor_tour --field field=page_size --message reset
            wait_until 5 settings_check reset
            card reset 10
            ;;
        settings-file-reload)
            test ! -e "$YARD_HOME/config/settings.json"
            settings_check reload
            trace settings-reload --message changed --event-field section=settings_editor_tour
            wait_until 8 settings_recognize reloaded Runner-fixture-reloaded 'Advanced Modified Reset'
            a11y name 'Reset Advanced' --pid "$app_pid" --role 'push button'
            a11y name Flag --pid "$app_pid" --role 'toggle button'
            ;;
        settings-completion)
            settings_check schema
            settings_target Preview 'toggle button'
            settings_change preview
            wait_until 5 settings_check schema-link
            printf 'The schema and its preserved reference were verified. This runner does not drive VS Code completion.\n'
            return 77
            ;;
        settings-builtins)
            settings_target Appearance 'list item'
            settings_target Mode 'combo box'
            settings_target Light 'check menu item'
            settings_change mode theme
            trace theme-apply --field mode=light --message applied
            wait_until 5 settings_check mode
            wait_until 8 settings_recognize theme-mode Light
            settings_input 'Ui font size' 18
            settings_change ui_font_size theme
            wait_until 5 settings_check font
            settings_input 'Ui font size' ''
            trace settings-reset --field section=theme --field field=ui_font_size --message reset
            wait_until 5 settings_check mode
            settings_target 'Ui density' 'combo box'
            settings_target compact 'check menu item'
            settings_change ui_density theme
            wait_until 5 settings_check density
            settings_target 'Ui density' 'combo box'
            settings_target 'Use default' 'check menu item'
            trace settings-reset --field section=theme --field field=ui_density --message reset
            wait_until 5 settings_check mode
            settings_target Network 'list item'
            wait_until 8 settings_recognize network Proxy
            settings_target Proxy entry
            a11y focused Proxy --pid "$app_pid" --role entry
            ;;
    esac
}

prepare_case() {
    run_case "$case_name" settings_case
}
