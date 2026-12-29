# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

broken_disk() {
    "$python" "$feature_root/$slug/checks.py" disk "$YARD_HOME" "$1"
}

broken_snapshot() {
    local path="$case_dir/$2-atspi.json"
    timeout 12s "$python" "$feature_root/managed-config/linux-a11y.py" "$app_pid" snapshot "$path" &&
        "$python" "$feature_root/$slug/checks.py" view "$path" "$1"
}

broken_view() {
    wait_until 6 broken_snapshot "$1" "${2:-$1}"
    shot "${2:-$1}"
}

broken_open() {
    timeout 5s xdotool key --clearmodifiers ctrl+comma
    trace settings-editor-open --message opened
    trace page-open --field page=settings_editor.settings
    broken_view "page-$1"
}

broken_confirm() {
    click 'Reset file'
    broken_view confirm "$1"
}

broken_case() {
    local manifest="$feature_root/$slug/feature.json" mode
    "$python" "$feature_root/$slug/checks.py" seed "$case_dir/home" "$case_name"
    # Keep warnings/errors globally, without unrelated keymap, theme and layout paths.
    YARD_LIFECYCLE=$("$python" -c 'import json, sys; print(json.load(open(sys.argv[1]))["case_lifecycle"])' "$manifest")
    export YARD_LIFECYCLE
    export "$tour_variable=broken"
    start_app
    trace settings-tour --field case=broken
    if [[ $case_name == broken-runtime ]]; then
        trace settings-load --message 'no settings file'
        test ! -e "$YARD_HOME/config/settings.json"
        click 'Break settings.json'
        broken_view toast-runtime
        trace settings-tour-break --message 'broken fixture written'
        trace settings-reload --level WARN --message 'the settings file cannot be read'
        trace toast-show --field kind=warning
        click Dismiss
        broken_open runtime
        broken_disk runtime
    else
        trace settings-load --level WARN --message 'the settings file cannot be read'
        if [[ $case_name == broken-startup || $case_name == broken-reset-refused ]]; then
            broken_view toast-startup
            trace toast-show --field kind=warning
            click Dismiss
        fi
        broken_open startup
    fi

    case "$case_name" in
        broken-startup) broken_disk startup ;;
        broken-refused-change)
            a11y invoke 'Automatic updates' --pid "$app_pid" --role 'toggle button'
            trace settings-editor-change --field section=updates --field field=automatic --level INFO --message refused
            broken_view change
            broken_disk change
            ;;
        broken-reset)
            broken_confirm before-cancel
            click Cancel
            broken_view cancel
            broken_disk cancel
            broken_confirm first-confirm
            click 'Confirm reset'
            broken_view reset
            broken_disk reset
            click Dismiss
            timeout 5s xdotool key --clearmodifiers ctrl+w
            trace page-close --field page=settings_editor.settings
            click 'Break settings.json'
            trace settings-tour-break --message 'broken fixture written'
            trace settings-reload --level WARN --message 'the settings file cannot be read'
            broken_open runtime
            broken_confirm second-confirm
            click 'Confirm reset'
            broken_view again
            broken_disk again
            ;;
        broken-reset-unchanged)
            broken_confirm confirm
            timeout 12s "$python" "$feature_root/$slug/checks.py" confirm-after-edit "$YARD_HOME" "$app_pid"
            broken_view unchanged
            broken_disk unchanged
            ;;
        broken-reset-refused)
            trace settings-schema-write --message written
            mode=$(stat -c %a "$YARD_HOME/config")
            # Run inside a subshell so the harness keeps its EXIT cleanup.
            (
                trap 'chmod "$mode" "$YARD_HOME/config"' EXIT
                chmod 555 "$YARD_HOME/config"
                broken_confirm confirm
                click 'Confirm reset'
                broken_view refused
                broken_disk refused
            )
            ;;
    esac
    "$python" "$scripts/tour-case.py" "$manifest" "$case_name" privacy --home "$YARD_HOME"
}

prepare_case() { run_case "$case_name" broken_case; }
