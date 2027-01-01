# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

settings_check() {
    "$python" "$feature_root/settings-ui/checks.py" "$1" "${case_home:-$case_dir/home}" "${@:2}"
}

settings_target() {
    local role=${2:-}
    if [[ -n $role ]]; then
        a11y select "$1" --pid "$app_pid" --role "$role" || return
    else
        a11y select "$1" --pid "$app_pid" || return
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

settings_preview_action() {
    case "$1" in
        01-appearance)
            settings_check preview-seed || return
            export "$tour_variable=1"
            start_app || return
            settings_key ctrl+comma || return
            "$python" "$feature_root/settings-page/linux-a11y.py" "$app_pid" open "$case_dir/settings-open-atspi.json" || return
            settings_target Appearance 'list item' || return
            a11y name Light --pid "$app_pid" --role 'combo box' || return
            ;;
        02-light-open|05-light-reopen)
            settings_target Light 'combo box' || return
            a11y name 'AAA Preview Light B' --pid "$app_pid" --role 'check menu item' || return
            ;;
        03-light-highlight|06-light-highlight|09-dark-highlight)
            settings_key Down || return
            printf 'Sent Down to the open theme list.\n'
            ;;
        04-light-escape|10-dark-escape)
            settings_key Escape || return
            a11y absent 'AAA Preview Light B' --pid "$app_pid" || return
            a11y absent 'AAA Preview Dark B' --pid "$app_pid" || return
            ;;
        07-light-enter)
            settings_key Return || return
            a11y absent 'AAA Preview Light A' --pid "$app_pid" || return
            ;;
        08-dark-open)
            settings_target Dark 'combo box' || return
            a11y name 'AAA Preview Dark B' --pid "$app_pid" --role 'check menu item' || return
            ;;
    esac
}

settings_preview_sample() {
    if ! timeout 8s import -window "$yard_window" -depth 8 "PNG24:$case_dir/$1.png"; then
        preview_capture_error=yes
        return 77
    fi
    settings_check preview "$1" "$case_dir/$1.png"
}

settings_theme_preview() {
    local step reason remaining=no failed=no preview_capture_error=no
    local -a steps=(01-appearance 02-light-open 03-light-highlight 04-light-escape
        05-light-reopen 06-light-highlight 07-light-enter 08-dark-open 09-dark-highlight 10-dark-escape)
    for step in "${steps[@]}"; do
        if [[ $remaining == yes ]]; then
            shot "$step" || true
            printf 'BLOCKED %s: not attempted after %s; screenshot shows the stopped desktop.\n' "$step" "$reason"
            continue
        fi
        if ! settings_preview_action "$step"; then
            reason="cannot drive $step (see preceding native-control or input error)"
            shot "$step" || true
            printf 'BLOCKED %s: %s.\n' "$step" "$reason"
            remaining=yes
            continue
        fi
        # Capture fresh frames while waiting for drawing and the asynchronous save.
        if ! wait_until 5 settings_preview_sample "$step"; then
            if [[ $preview_capture_error == yes ]]; then
                reason="screenshot capture unavailable at $step"
                printf 'BLOCKED %s: %s.\n' "$step" "$reason"
            else
                reason="failed observation at $step"
                printf 'FAIL %s: theme surface or settings bytes did not match; see %s.png.\n' "$step" "$step"
                failed=yes
            fi
            remaining=yes
        fi
    done
    [[ $failed == no ]] || return 1
    [[ $remaining == no ]] || return 77
}

settings_case() {
    if [[ $case_name == settings-theme-preview ]]; then
        settings_theme_preview
        return
    fi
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
