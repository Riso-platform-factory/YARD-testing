# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

kblayout_check() {
    "$python" "$feature_root/keyboard-layouts/checks.py" "$@"
}

kblayout_card() {
    local image=$1
    shift
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image-2x.png" &&
        timeout 6s convert "$case_dir/$image-2x.png" -crop 1120x620+0+0 +repage -colorspace gray "$case_dir/$image.png" &&
        "$python" "$scripts/results.py" ocr tesseract "$case_dir/$image.png" "$@" --phrase
}

kblayout_wait_card() {
    local image=$1
    shift
    wait_until 8 kblayout_card "$image" "$@"
}

kblayout_key() {
    timeout 5s xdotool key --clearmodifiers "$@"
}

kblayout_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

kblayout_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window"
    kblayout_key alt+F4
    wait_until 15 kblayout_exited
    wait "$app_pid" || true
    app_pid=''
}

kblayout_case() {
    local home="$case_dir/home"
    case "$case_name" in
        kblayout-inactive)
            unset "$tour_variable"
            start_app
            sleep 0.4
            kblayout_check inactive "$home"
            ;;
        kblayout-us)
            export "$tour_variable=1"
            start_app
            trace keyboard-layout-tour-init
            trace keyboard-layout --message 'current layout'
            kblayout_wait_card startup 'Keyboard layout' 'Layout id' 'Bindings'

            kblayout_key ctrl+bracketleft
            trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Bracket' --message fired
            kblayout_key ctrl+shift+z
            trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::ShiftZ' --message fired
            kblayout_key ctrl+grave
            trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Backtick' --message fired
            kblayout_wait_card after-us 'Backtick'
            ;;
        kblayout-switch)
            if ! command -v setxkbmap >/dev/null 2>&1; then
                printf 'setxkbmap is not installed on this runner.\n' >&2
                return 77
            fi
            kblayout_orig_layout=$(setxkbmap -query | awk '/^layout:/{print $2}')
            kblayout_orig_layout=${kblayout_orig_layout:-us}
            restore_layout_cleanup() {
                cleanup_case
                if [[ -n ${kblayout_orig_layout:-} ]]; then
                    setxkbmap "$kblayout_orig_layout" >/dev/null 2>&1 || true
                fi
            }
            trap restore_layout_cleanup EXIT

            export "$tour_variable=1"
            start_app
            trace keyboard-layout --message 'current layout'

            if ! setxkbmap de 2>&1; then
                printf 'setxkbmap de failed on the dummy Xorg server.\n' >&2
                return 77
            fi
            sleep 0.6
            # On Linux, pinned GPUI has no layout mapper; shortcuts match the typed character and no rebuild fires.
            kblayout_key ctrl+shift+z
            trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::ShiftZ' --message fired
            kblayout_check linux-no-change "$home"
            shot switched-de

            setxkbmap "$kblayout_orig_layout"
            sleep 0.5
            kblayout_key ctrl+bracketleft
            trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Bracket' --message fired
            kblayout_check linux-no-change "$home"
            shot restored-us
            ;;
    esac
    kblayout_close_clean
}

prepare_case() {
    run_case "$case_name" kblayout_case
}
