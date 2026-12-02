# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

kblayout_check() {
    "$python" "$feature_root/keyboard-layouts/checks.py" "$@"
}

kblayout_card() {
    local image=$1
    shift
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image-2x.png" &&
        timeout 6s convert "$case_dir/$image-2x.png" -crop 900x400+0+0 +repage -colorspace gray "$case_dir/$image.png" &&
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
            local orig_layout
            orig_layout=$(setxkbmap -query | awk '/^layout:/{print $2}')
            orig_layout=${orig_layout:-us}
            restore_layout() {
                setxkbmap "$orig_layout" >/dev/null 2>&1 || true
            }
            trap 'restore_layout; cleanup_case' EXIT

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

            setxkbmap "$orig_layout"
            sleep 0.5
            kblayout_key ctrl+bracketleft
            trace keyboard-layout-tour-action --field 'action=keyboard_layout_tour::Bracket' --message fired
            kblayout_check linux-no-change "$home"
            shot restored-us
            ;;
    esac
}

prepare_case() {
    run_case "$case_name" kblayout_case
}
