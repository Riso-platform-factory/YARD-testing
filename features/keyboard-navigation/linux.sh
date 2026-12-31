# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

kbnav_atspi() {
    timeout 16s "$python" "$feature_root/keyboard-navigation/linux-atspi.py" "$@" --pid "$app_pid"
}

kbnav_check() {
    "$python" "$feature_root/keyboard-navigation/checks.py" "$@"
}

kbnav_key() {
    timeout 5s xdotool key --clearmodifiers "$@"
}

kbnav_json() {
    "$python" -c 'import json, sys; d = json.loads(sys.argv[1]); print(d[sys.argv[2]])' "$1" "$2"
}

kbnav_bounds_size() {
    "$python" -c 'import json, sys; b = json.loads(sys.argv[1])["bounds"]; print("{}x{}".format(b["w"], b["h"]))' "$1"
}

kbnav_start() {
    local mode=${1:-}
    export YARD_LIFECYCLE="${YARD_LIFECYCLE},yard_shell=trace,yard_ui=trace"
    if [[ -n $mode ]]; then
        export "$tour_variable=$mode"
    else
        unset "$tour_variable"
    fi
    start_app
}

kbnav_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

kbnav_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window"
    kbnav_key alt+F4
    wait_until 15 kbnav_exited
    wait "$app_pid" || true
    app_pid=''
}

kbnav_case() {
    local info before_size after_size id_a id_b id_c id_d id_e id_prev id_curr
    case "$case_name" in
        kbnav-inactive)
            kbnav_start ''
            sleep 0.4
            a11y absent 'Tour input' --pid "$app_pid"
            a11y absent 'Open modal with fields' --pid "$app_pid"
            kbnav_check trace inactive "$case_dir/home"
            ;;
        kbnav-controls)
            kbnav_start controls
            trace keyboard-nav-tour-init --field mode=controls

            # Mouse click must activate without drawing a focus ring.
            info=$(kbnav_atspi click --name Button --role 'push button')
            before_size=$(kbnav_bounds_size "$info")
            trace keyboard-nav-tour-activate --field control=Button --message activated --event-field detail=pressed
            sleep 0.15
            kbnav_atspi crop-control --name Button --role 'push button' --out "$case_dir/button-click.png" >/dev/null
            kbnav_check ring "$case_dir/button-click.png" 'Button after mouse click' absent

            # S47: F6 lands on Toggle Left Side Bar; Tab visits active page tab, Tours Activity Bar
            # icon, Cases tab, and all enabled controls, skipping Disabled and wrapping back.
            kbnav_key F6
            kbnav_atspi wait-focus --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name 'Keyboard navigation' --role 'page tab' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name Tours --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name controls --role 'page tab' >/dev/null
            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name Button --role 'push button')
            id_a=$(kbnav_json "$info" identity)
            after_size=$(kbnav_bounds_size "$info")
            [[ $before_size == "$after_size" ]] || {
                printf 'Button size shifted on focus: before=%s after=%s\n' "$before_size" "$after_size" >&2
                return 1
            }
            sleep 0.15
            kbnav_atspi crop-focus --out "$case_dir/button-tab.png" >/dev/null
            kbnav_check ring "$case_dir/button-tab.png" 'Button after Tab' present

            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name Add --role 'push button')
            id_b=$(kbnav_json "$info" identity)
            kbnav_atspi crop-focus --out "$case_dir/icon-tab.png" >/dev/null
            kbnav_check ring "$case_dir/icon-tab.png" 'Icon button Add after Tab' present

            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name Preview)
            id_c=$(kbnav_json "$info" identity)

            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name Choice)
            id_d=$(kbnav_json "$info" identity)

            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name 'Tour input')
            id_e=$(kbnav_json "$info" identity)

            # Wrapping must skip Disabled and return through Toggle Left Side Bar, Keyboard navigation,
            # Tours, and Cases tab to Button.
            kbnav_key Tab
            kbnav_atspi wait-focus --name Dismiss --role 'push button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name 'Keyboard navigation' --role 'page tab' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name Tours --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name controls --role 'page tab' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --identity "$id_a" >/dev/null

            # Shift+Tab walks the exact same order backwards.
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --name controls --role 'page tab' >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --name Tours --role 'push button,toggle button' >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --name 'Keyboard navigation' --role 'page tab' >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --name Dismiss --role 'push button' >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --identity "$id_e" >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --identity "$id_d" >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --identity "$id_c" >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --identity "$id_b" >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --identity "$id_a" >/dev/null

            # Space/Enter activation on each control.
            kbnav_key space
            trace keyboard-nav-tour-activate --field control=Button --message activated --minimum 2
            kbnav_key Tab
            kbnav_atspi wait-focus --identity "$id_b" >/dev/null
            kbnav_key Return
            trace keyboard-nav-tour-activate --field 'control=Icon button' --message activated --event-field detail=pressed
            kbnav_key Tab
            kbnav_atspi wait-focus --identity "$id_c" >/dev/null
            kbnav_key space
            trace keyboard-nav-tour-activate --field control=Switch --message activated --event-field detail=on
            kbnav_key Tab
            kbnav_atspi wait-focus --identity "$id_d" >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --identity "$id_e" >/dev/null
            timeout 5s xdotool type --clearmodifiers 'hello'
            kbnav_key Return
            trace keyboard-nav-tour-activate --field 'control=Text input' --message activated --event-field detail=hello

            # Tab out of text input moves focus without inserting a tab character.
            kbnav_key Tab
            kbnav_atspi wait-focus --name Dismiss --role 'push button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name 'Keyboard navigation' --role 'page tab' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name Tours --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name controls --role 'page tab' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --identity "$id_a" >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --name controls --role 'page tab' >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --name Tours --role 'push button,toggle button' >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --name 'Keyboard navigation' --role 'page tab' >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --name Dismiss --role 'push button' >/dev/null
            kbnav_key shift+Tab
            info=$(kbnav_atspi wait-focus --identity "$id_e")
            kbnav_key Return
            trace keyboard-nav-tour-activate --field 'control=Text input' --message activated --event-field detail=hello --minimum 2
            kbnav_check trace controls "$case_dir/home"
            ;;
        kbnav-dropdown)
            kbnav_start controls
            trace keyboard-nav-tour-init --field mode=controls

            # Toggle Left Side Bar -> page tab -> Tours icon -> Cases tab -> card controls in drawing order.
            kbnav_key F6
            kbnav_atspi wait-focus --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name 'Keyboard navigation' --role 'page tab' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name Tours --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name controls --role 'page tab' >/dev/null
            kbnav_key Tab Tab Tab Tab
            info=$(kbnav_atspi wait-focus --name Choice)
            id_d=$(kbnav_json "$info" identity)
            kbnav_key space
            a11y name Gamma --pid "$app_pid"
            sleep 0.15
            kbnav_key Down End Home End space
            trace keyboard-nav-tour-activate --field control=Dropdown --message activated --event-field detail=Gamma
            a11y absent Beta --pid "$app_pid"

            # Reopen and close with Tab; focus and ring must return to the trigger.
            kbnav_key space
            a11y name Beta --pid "$app_pid"
            sleep 0.15
            kbnav_key Tab
            a11y absent Beta --pid "$app_pid"
            kbnav_atspi wait-focus --identity "$id_d" >/dev/null
            sleep 0.15
            kbnav_atspi crop-focus --out "$case_dir/dropdown-after-tab.png" >/dev/null
            kbnav_check ring "$case_dir/dropdown-after-tab.png" 'Dropdown trigger after Tab close' present
            ;;
        kbnav-modal)
            kbnav_start modal
            trace keyboard-nav-tour-init --field mode=modal

            kbnav_key F6
            kbnav_atspi wait-focus --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name 'Keyboard navigation' --role 'page tab' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name Tours --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name modal --role 'page tab' >/dev/null
            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name 'Open modal with fields' --role 'push button')
            id_a=$(kbnav_json "$info" identity)
            kbnav_key Return
            a11y name Done --pid "$app_pid"

            # Tab through First field -> Second field -> Field 3..20 -> Done -> wraps to First field.
            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name 'First field')
            id_b=$(kbnav_json "$info" identity)
            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name 'Second field')
            id_c=$(kbnav_json "$info" identity)
            local field_idx
            for field_idx in {3..20}; do
                kbnav_key Tab
                kbnav_atspi wait-focus --name "Field $field_idx" >/dev/null
            done
            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name Done --role 'push button')
            id_d=$(kbnav_json "$info" identity)
            kbnav_key Tab
            kbnav_atspi wait-focus --identity "$id_b" >/dev/null
            kbnav_key shift+Tab
            kbnav_atspi wait-focus --identity "$id_d" >/dev/null

            kbnav_key Escape
            a11y absent Done --pid "$app_pid"
            trace modal-hide --message 'focus restored'
            kbnav_atspi wait-focus --identity "$id_a" >/dev/null
            sleep 0.15
            kbnav_atspi crop-focus --out "$case_dir/modal-launcher-restored.png" >/dev/null
            kbnav_check ring "$case_dir/modal-launcher-restored.png" 'Modal launcher after Escape' present

            # Modal without controls keeps focus on itself and restores on Escape.
            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name 'Open modal without controls' --role 'push button')
            id_e=$(kbnav_json "$info" identity)
            kbnav_key Return
            info=$(kbnav_atspi wait-focus --name 'Modal without controls')
            id_prev=$(kbnav_json "$info" identity)
            kbnav_key Tab
            sleep 0.15
            info=$(kbnav_atspi focus)
            id_curr=$(kbnav_json "$info" identity)
            [[ $id_curr == "$id_prev" ]] || {
                printf 'Empty modal lost focus on Tab: before=%s after=%s\n' "$id_prev" "$id_curr" >&2
                return 1
            }
            kbnav_key Escape
            trace modal-hide --message 'focus restored' --minimum 2
            kbnav_atspi wait-focus --identity "$id_e" >/dev/null
            kbnav_check trace modal "$case_dir/home"
            ;;
        kbnav-palette-and-settings)
            kbnav_start controls
            kbnav_key ctrl+shift+p
            # Native focus follows the query's active descendant (S34).
            kbnav_atspi find --name Command >/dev/null
            info=$(kbnav_atspi wait-focus --role 'list item')
            id_a=$(kbnav_json "$info" identity)
            kbnav_key Tab
            sleep 0.15
            info=$(kbnav_atspi focus)
            [[ $(kbnav_json "$info" identity) == "$id_a" ]] || {
                printf 'Palette Tab moved focus out of Command query: %s\n' "$info" >&2
                return 1
            }
            kbnav_key shift+Tab
            sleep 0.15
            info=$(kbnav_atspi focus)
            [[ $(kbnav_json "$info" identity) == "$id_a" ]] || {
                printf 'Palette Shift+Tab moved focus out of Command query: %s\n' "$info" >&2
                return 1
            }
            timeout 5s xdotool type --clearmodifiers 'Close Page'
            info=$(kbnav_atspi find --name Command --text 'Close Page')
            [[ $(kbnav_json "$info" text) == 'Close Page' ]] || {
                printf 'Palette keys no longer type into Command: %s\n' "$info" >&2
                return 1
            }
            kbnav_key Escape
            a11y absent Command --pid "$app_pid"

            # Open Settings and verify Tab traverses multiple distinct controls.
            kbnav_key ctrl+comma
            trace settings-editor-open --message opened
            "$python" "$feature_root/settings-page/linux-a11y.py" "$app_pid" open "$case_dir/settings-open-atspi.json"
            local seen_ids='' count=0 step
            for step in 1 2 3 4 5 6; do
                kbnav_key Tab
                sleep 0.12
                info=$(kbnav_atspi focus)
                id_curr=$(kbnav_json "$info" identity)
                printf 'Settings Tab %s: %s\n' "$step" "$info"
                if [[ $seen_ids != *"|$id_curr|"* ]]; then
                    seen_ids="${seen_ids}|$id_curr|"
                    count=$((count + 1))
                fi
            done
            (( count >= 3 )) || {
                printf 'Expected Tab in Settings to visit at least 3 distinct controls, saw %s\n' "$count" >&2
                return 1
            }
            shot settings-tab
            ;;
        kbnav-composites)
            kbnav_start composites
            trace keyboard-nav-tour-init --field mode=composites

            # Toggle Left Side Bar -> page tab -> Tours icon -> Cases tab -> card Tab bar (Alpha).
            kbnav_key F6
            kbnav_atspi wait-focus --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name 'Keyboard navigation' --role 'page tab' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name Tours --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name composites --role 'page tab' >/dev/null
            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name Alpha)
            id_a=$(kbnav_json "$info" identity)
            sleep 0.15
            kbnav_atspi crop-focus --out "$case_dir/tab-alpha.png" >/dev/null
            kbnav_check ring "$case_dir/tab-alpha.png" 'Tab Alpha after Tab' present

            kbnav_key Right
            kbnav_atspi wait-focus --name Beta >/dev/null
            kbnav_key Right
            kbnav_atspi wait-focus --name Gamma >/dev/null
            kbnav_key End
            kbnav_atspi wait-focus --name Gamma >/dev/null
            kbnav_key Home
            kbnav_atspi wait-focus --identity "$id_a" >/dev/null

            # Tab leaves tab bar in one stop and lands on list Row 1 (identified by AT-SPI identity).
            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --role 'list item')
            id_b=$(kbnav_json "$info" identity)
            kbnav_key Up
            sleep 0.12
            info=$(kbnav_atspi focus)
            [[ $(kbnav_json "$info" identity) == "$id_b" ]] || {
                printf 'List Up at Row 1 moved focus unexpectedly: %s\n' "$info" >&2
                return 1
            }
            kbnav_key Down
            info=$(kbnav_atspi wait-focus --role 'list item' --not-identity "$id_b")
            id_c=$(kbnav_json "$info" identity)
            kbnav_key Down
            info=$(kbnav_atspi wait-focus --role 'list item' --not-identity "$id_c")
            id_d=$(kbnav_json "$info" identity)
            kbnav_key Return
            trace keyboard-nav-tour-activate --field control=List --message activated --event-field 'detail=Row 3'
            kbnav_key End
            info=$(kbnav_atspi wait-focus --role 'list item' --not-identity "$id_d")
            id_e=$(kbnav_json "$info" identity)
            kbnav_key Down
            sleep 0.12
            info=$(kbnav_atspi focus)
            [[ $(kbnav_json "$info" identity) == "$id_e" ]] || {
                printf 'List Down at Row 5 moved focus unexpectedly: %s\n' "$info" >&2
                return 1
            }

            # Tab leaves list in one stop and enters toolbar on One.
            kbnav_key Tab
            kbnav_atspi wait-focus --name One --role 'push button' >/dev/null
            kbnav_key Right
            kbnav_atspi wait-focus --name Two --role 'push button' >/dev/null
            kbnav_key Right
            kbnav_atspi wait-focus --name Three --role 'push button' >/dev/null
            kbnav_key Right
            sleep 0.12
            kbnav_atspi wait-focus --name Three --role 'push button' >/dev/null
            kbnav_key Left
            kbnav_atspi wait-focus --name Two --role 'push button' >/dev/null

            # Each toolbar button is its own Tab stop; toolbar itself never takes focus.
            kbnav_key Tab
            kbnav_atspi wait-focus --name Three --role 'push button' >/dev/null
            kbnav_key Tab
            info=$(kbnav_atspi wait-focus --name 'Tour input')
            id_prev=$(kbnav_json "$info" identity)
            timeout 5s xdotool type --clearmodifiers 'abc'
            kbnav_key Left Right Home End
            sleep 0.12
            info=$(kbnav_atspi focus)
            [[ $(kbnav_json "$info" identity) == "$id_prev" ]] || {
                printf 'Arrows inside Tour input moved focus: %s\n' "$info" >&2
                return 1
            }
            kbnav_key Tab
            kbnav_atspi wait-focus --name Dismiss --role 'push button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name 'Keyboard navigation' --role 'page tab' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name Tours --role 'push button,toggle button' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --name composites --role 'page tab' >/dev/null
            kbnav_key Tab
            kbnav_atspi wait-focus --identity "$id_a" >/dev/null
            kbnav_check trace composites "$case_dir/home"
            ;;
    esac
    kbnav_close_clean
}

prepare_case() {
    run_case "$case_name" kbnav_case
}
