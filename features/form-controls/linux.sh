# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

fc_atspi() {
    timeout 16s "$python" "$feature_root/form-controls/linux-atspi.py" "$@" --pid "$app_pid"
}

fc_check() {
    "$python" "$feature_root/form-controls/checks.py" "$@"
}

fc_key() {
    timeout 5s xdotool key --clearmodifiers "$@"
}

fc_type() {
    timeout 8s xdotool type --delay 30 --clearmodifiers "$1"
}

fc_stepper_y() {
    fc_atspi find --name 'Font size' | "$python" -c 'import json,sys; print(json.load(sys.stdin)["bounds"]["y"])'
}

fc_drag() {
    local x0=$1 y0=$2 x1=$3 y1=$4 step cx cy
    timeout 5s xdotool mousemove "$x0" "$y0" mousedown 1
    for step in 1 2 3 4 5 6 7 8; do
        cx=$((x0 + (x1 - x0) * step / 8))
        cy=$((y0 + (y1 - y0) * step / 8))
        timeout 5s xdotool mousemove "$cx" "$cy"
        sleep 0.04
    done
    timeout 5s xdotool mouseup 1
}

fc_start() {
    local enabled=${1:-}
    if [[ -n $enabled ]]; then
        export "$tour_variable=$enabled"
    else
        unset "$tour_variable"
    fi
    start_app
}

fc_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

fc_assert_json() {
    "$python" -c 'import json, sys; d = json.loads(sys.argv[1]); expr = sys.argv[2]
if not eval(expr, {"__builtins__": {}}, {"d": d, "abs": abs}):
    raise SystemExit(f"Assertion failed: {expr}; node={d}")' "$1" "$2"
}

fc_wait_node_expr() {
    local name=$1 expr=$2 info
    shift 2
    local deadline=$((SECONDS + 6))
    while (( SECONDS < deadline )); do
        info=$(fc_atspi find --name "$name" "$@")
        if "$python" -c 'import json, sys; d = json.loads(sys.argv[1])
raise SystemExit(0 if eval(sys.argv[2], {"__builtins__": {}}, {"d": d, "abs": abs}) else 1)' "$info" "$expr"; then
            printf '%s\n' "$info"
            return 0
        fi
        sleep 0.15
    done
    printf 'Timed out waiting for %s to satisfy %s; last=%s\n' "$name" "$expr" "$info" >&2
    return 1
}

fc_wait_view_selection() {
    local selected=$1 other=$2
    fc_wait_node_expr "$selected" 'd["enabled"] and d["sensitive"] and d["focused"] and (d["checked"] or d["selected"])' \
        --role 'radio button' --parent-name View >/dev/null
    fc_wait_node_expr "$other" 'd["enabled"] and d["sensitive"] and not (d["checked"] or d["selected"])' \
        --role 'radio button' --parent-name View >/dev/null
}

fc_case() {
    local info step f_name fy dec_info inc_info lh_info lh_text dec_atspi_disabled inc_atspi_disabled bx by bw bh cx cy

    case "$case_name" in
        fc-inactive)
            fc_start ''
            sleep 0.4
            fc_atspi absent --name 'Wrap lines' >/dev/null
            fc_atspi absent --name 'Font size' >/dev/null
            fc_atspi absent --name Volume >/dev/null
            fc_check trace inactive "$case_dir/home"
            ;;

        fc-toggles-and-disabled)
            fc_start 1
            trace form-controls-tour-init

            # Verify initial states of checkboxes and switches.
            info=$(fc_atspi find --name 'Wrap lines')
            fc_assert_json "$info" 'not d["checked"] and not d["indeterminate"]'
            info=$(fc_atspi find --name 'Include headings')
            fc_assert_json "$info" 'd["checked"]'
            info=$(fc_atspi find --name 'Select all')
            fc_assert_json "$info" 'd["indeterminate"]'
            info=$(fc_atspi find --name Locked)
            fc_assert_json "$info" 'not d["enabled"] or not d["sensitive"]'

            # accesskit_atspi_common 0.19.1 maps Role::Switch -> AtspiRole::ToggleButton
            # and Toggled::True -> State::Pressed (src/node.rs:115,364-371), not State::Checked.
            info=$(fc_atspi find --name 'Show whitespace')
            fc_assert_json "$info" 'not d["pressed"]'
            info=$(fc_atspi find --name Notifications)
            fc_assert_json "$info" 'd["pressed"]'
            info=$(fc_atspi find --name 'Sync disabled')
            fc_assert_json "$info" 'd["pressed"] and (not d["enabled"] or not d["sensitive"])'

            # Click Wrap lines -> Checked -> Unchecked.
            fc_atspi click --name 'Wrap lines' >/dev/null
            trace form-control-change --field control=checkbox --message 'reporting form control change'
            fc_wait_node_expr 'Wrap lines' 'd["checked"]' >/dev/null
            fc_atspi click --name 'Wrap lines' >/dev/null
            fc_wait_node_expr 'Wrap lines' 'not d["checked"]' >/dev/null

            # Select all: Indeterminate -> Checked.
            fc_atspi click --name 'Select all' >/dev/null
            fc_wait_node_expr 'Select all' 'd["checked"] and not d["indeterminate"]' >/dev/null

            # Switch label click: Show whitespace toggles ONCE (Off -> On), not twice.
            fc_atspi click-right --name 'Show whitespace' >/dev/null
            trace form-control-change --field control=switch --message 'reporting form control change'
            fc_wait_node_expr 'Show whitespace' 'd["pressed"]' >/dev/null

            # Keyboard focus ring + Space/Enter on Wrap lines.
            fc_atspi click --name Notifications >/dev/null
            # Walk with Shift+Tab or start from first control via Tab after clicking empty heading area:
            # Instead, Tab through until Wrap lines is focused so keyboard focus ring is active.
            for step in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24; do
                fc_key Tab
                sleep 0.08
                info=$(fc_atspi focus)
                f_name=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["name"])' "$info")
                if [[ $f_name == 'Locked' || $f_name == 'Sync disabled' ]]; then
                    printf 'Tab unexpectedly focused disabled control %s\n' "$f_name" >&2
                    return 1
                fi
                if [[ $f_name == 'Wrap lines' ]]; then
                    break
                fi
            done
            fc_atspi wait-focus --name 'Wrap lines' >/dev/null
            sleep 0.15
            fc_atspi crop --name 'Wrap lines' --out "$case_dir/checkbox-ring.png" >/dev/null
            fc_check ring "$case_dir/checkbox-ring.png" 'Wrap lines after Tab' present

            fc_key space
            fc_wait_node_expr 'Wrap lines' 'd["checked"]' >/dev/null
            fc_key Return
            fc_wait_node_expr 'Wrap lines' 'not d["checked"]' >/dev/null

            # Disabled controls ignore clicks.
            fc_atspi click --name Locked >/dev/null
            fc_atspi click --name 'Sync disabled' >/dev/null
            sleep 0.2
            info=$(fc_atspi find --name Locked)
            fc_assert_json "$info" 'not d["checked"]'
            info=$(fc_atspi find --name 'Sync disabled')
            fc_assert_json "$info" 'd["pressed"]'
            fc_check trace no-disabled-change "$case_dir/home"
            ;;

        fc-radios)
            fc_start 1
            trace form-controls-tour-init

            # Verify initial states of Appearance and Density radio groups.
            info=$(fc_atspi find --name Light --role 'radio button')
            fc_assert_json "$info" 'd["checked"] or d["selected"]'
            info=$(fc_atspi find --name Dark --role 'radio button')
            fc_assert_json "$info" 'not d["checked"]'
            info=$(fc_atspi find --name 'Follow the system' --role 'radio button')
            fc_assert_json "$info" 'not d["enabled"] or not d["sensitive"]'
            info=$(fc_atspi find --name Comfortable --role 'radio button')
            fc_assert_json "$info" 'not d["checked"]'

            # Tab into Appearance: must land on Light (the checked option), skipping disabled controls.
            for step in 1 2 3 4 5 6 7 8 9 10 11 12 13 14; do
                fc_key Tab
                sleep 0.08
                info=$(fc_atspi focus)
                f_name=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["name"])' "$info")
                if [[ $f_name == 'Light' ]]; then
                    break
                fi
            done
            fc_atspi wait-focus --name Light >/dev/null

            # Arrows move and check, skip Follow the system, and wrap.
            fc_key Down
            fc_atspi wait-focus --name Dark >/dev/null
            fc_wait_node_expr Dark 'd["checked"] or d["selected"]' >/dev/null
            trace form-control-change --field control=radio_group --message 'reporting form control change'

            fc_key Down
            fc_atspi wait-focus --name Light >/dev/null
            fc_wait_node_expr Light 'd["checked"] or d["selected"]' >/dev/null

            fc_key Up
            fc_atspi wait-focus --name Dark >/dev/null
            fc_key Left
            fc_atspi wait-focus --name Light >/dev/null
            fc_key Right
            fc_atspi wait-focus --name Dark >/dev/null

            # One Tab leaves Appearance and enters Density on Comfortable WITHOUT checking it.
            fc_key Tab
            fc_atspi wait-focus --name Comfortable >/dev/null
            info=$(fc_atspi find --name Comfortable --role 'radio button')
            fc_assert_json "$info" 'not d["checked"]'

            # Space checks Comfortable; arrows move between Comfortable and Compact.
            fc_key space
            fc_wait_node_expr Comfortable 'd["checked"] or d["selected"]' >/dev/null
            fc_key Right
            fc_atspi wait-focus --name Compact >/dev/null
            fc_wait_node_expr Compact 'd["checked"] or d["selected"]' >/dev/null
            fc_key Left
            fc_atspi wait-focus --name Comfortable >/dev/null
            fc_key Down
            fc_atspi wait-focus --name Compact >/dev/null
            fc_key Up
            fc_atspi wait-focus --name Comfortable >/dev/null

            # View is one Tab stop. Its arrows move both focus and selection.
            fc_key Tab
            fc_wait_view_selection List Grid
            fc_key Right
            fc_wait_view_selection Grid List
            fc_key Left
            fc_wait_view_selection List Grid

            fc_wait_node_expr Grid 'not d["enabled"] and not d["sensitive"] and (d["checked"] or d["selected"])' \
                --role 'radio button' --parent-name 'Disabled view' >/dev/null

            fc_key Tab
            fc_atspi wait-focus --name Name >/dev/null
            ;;

        fc-text-fields-and-privacy)
            fc_start 1
            trace form-controls-tour-init

            # Error toggle on Name: border and description change, then restore.
            fc_atspi crop --name Name --out "$case_dir/name-normal.png" --scale 100 --pad 4 --extra-bottom 28 >/dev/null
            fc_atspi click --name 'Toggle required error' --role 'push button' >/dev/null
            fc_wait_node_expr Name '"Required" in d["description"]' >/dev/null
            sleep 0.15
            fc_atspi crop --name Name --out "$case_dir/name-error.png" --scale 100 --pad 4 --extra-bottom 28 >/dev/null
            fc_check diff-images "$case_dir/name-normal.png" "$case_dir/name-error.png" 30 'Name error state'
            atspi_frame_ocr form-controls "$case_dir/name-error-2x.png" crop-below --name Name --scale 200 --pad 16 --below 34 -- --present Required
            fc_atspi click --name 'Toggle required error' --role 'push button' >/dev/null
            fc_wait_node_expr Name '"Required" not in d["description"]' >/dev/null

            # Password field: masked bullets, copy refused, never logged.
            info=$(fc_atspi find --name Password)
            printf 'Password AT-SPI: %s\n' "$info"
            fc_atspi crop --name Password --out "$case_dir/password-empty.png" --scale 100 >/dev/null
            fc_atspi click --name Password >/dev/null
            sleep 0.1
            fc_type 'S3cr3tP4ss!'
            sleep 0.2
            fc_atspi crop --name Password --out "$case_dir/password-filled.png" --scale 100 >/dev/null
            fc_check diff-images "$case_dir/password-empty.png" "$case_dir/password-filled.png" 20 'Password bullets rendered'
            atspi_frame_ocr form-controls "$case_dir/password-filled-2x.png" crop --name Password --scale 200 --pad 0 -- --absent 'S3cr3t' --absent 'P4ss'
            fc_key ctrl+a
            sleep 0.08
            fc_key ctrl+c
            sleep 0.1
            fc_atspi click --name Name >/dev/null
            sleep 0.1
            fc_key ctrl+v
            sleep 0.15
            atspi_frame_ocr form-controls "$case_dir/name-after-pw-copy.png" crop --name Name --scale 200 --pad 0 -- --absent 'S3cr3t' --absent 'P4ss'

            # Code field: max_length(6) cuts 8 typed digits to 6 and logs text-field-limit.
            fc_atspi click --name Code >/dev/null
            sleep 0.1
            fc_type '84729163'
            trace text-field-limit
            sleep 0.2
            atspi_frame_ocr form-controls "$case_dir/code-counter.png" crop-below --name Code --scale 200 --pad 16 --below 38 -- --present '6/6'
            atspi_frame_ocr form-controls "$case_dir/code-value.png" crop --name Code --scale 200 --pad 0 -- --psm 11 --present '847291' --absent '84729163'

            # Read-only & Disabled fields.
            info=$(fc_atspi find --name 'Read-only')
            fc_assert_json "$info" 'd["read_only"] or not d["editable"]'
            info=$(fc_atspi find --name Disabled)
            fc_assert_json "$info" 'not d["enabled"] or not d["sensitive"]'
            fc_atspi click --name 'Read-only' >/dev/null
            sleep 0.1
            fc_key ctrl+a
            sleep 0.08
            fc_key ctrl+c
            sleep 0.08
            fc_type 'NOEDIT_SENTINEL'
            sleep 0.15
            fc_atspi click --name Name >/dev/null
            sleep 0.1
            fc_key ctrl+v
            sleep 0.15
            fc_wait_node_expr Name 'd["text"] and "select and copy" in d["text"]' >/dev/null
            atspi_frame_ocr form-controls "$case_dir/name-pasted-ro.png" crop --name Name --scale 200 --pad 0 -- --present 'select and copy'

            # Privacy audit: no typed value in logs.
            fc_check trace no-leaks "$case_dir/home" 'S3cr3tP4ss!' '84729163' '847291' 'NOEDIT_SENTINEL'
            ;;

        fc-number-fields)
            fc_start 1
            trace form-controls-tour-init

            # Initial values and ranges via AT-SPI Value.
            info=$(fc_atspi wait-value --name 'Font size' --expected 14)
            fc_assert_json "$info" 'd["min"] == 6 and d["max"] == 72'
            fy=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["y"])' "$info")
            fc_atspi wait-value --name 'Line height' --expected 1.5 >/dev/null

            # Font size keys: Up, Down, PageUp, PageDown, clamp at 6 (Decrement disabled) and 72 (Increment disabled).
            # Capture enabled stepper buttons at value=14 for visual opacity(0.4) comparison at bounds.
            fc_atspi crop --name Decrement --near-y "$(fc_stepper_y)" --out "$case_dir/dec-enabled.png" --scale 100 --pad 0 >/dev/null
            fc_atspi crop --name Increment --near-y "$(fc_stepper_y)" --out "$case_dir/inc-enabled.png" --scale 100 --pad 0 >/dev/null
            fc_atspi click --name 'Font size' >/dev/null
            sleep 0.1
            fc_key Up
            fc_atspi wait-value --name 'Font size' --expected 15 >/dev/null
            fc_key Down
            fc_atspi wait-value --name 'Font size' --expected 14 >/dev/null
            fc_key Page_Up
            fc_atspi wait-value --name 'Font size' --expected 24 >/dev/null
            fc_key Page_Down
            fc_atspi wait-value --name 'Font size' --expected 14 >/dev/null
            fc_key Page_Down
            fc_atspi wait-value --name 'Font size' --expected 6 >/dev/null
            sleep 0.15
            dec_atspi_disabled=no
            inc_atspi_disabled=no
            dec_info=$(fc_atspi find --name Decrement --near-y "$(fc_stepper_y)")
            if "$python" -c 'import json, sys; d = json.loads(sys.argv[1]); raise SystemExit(0 if (not d["enabled"] or not d["sensitive"]) else 1)' "$dec_info"; then
                dec_atspi_disabled=yes
                printf 'Decrement at min=6 reported disabled in AT-SPI: %s\n' "$dec_info"
            else
                printf 'Known: YARD#27 — AT-SPI kept Enabled|Sensitive on disabled Decrement push button at min=6: %s; continuing to verify disabled opacity diff, click refusal, and all remaining checks.\n' "$dec_info"
            fi
            fc_atspi crop --name Decrement --near-y "$(fc_stepper_y)" --out "$case_dir/dec-disabled.png" --scale 100 --pad 0 >/dev/null
            fc_check diff-images "$case_dir/dec-enabled.png" "$case_dir/dec-disabled.png" 10 'Decrement disabled opacity at min=6'
            fc_atspi click --name Decrement --near-y "$(fc_stepper_y)" >/dev/null
            sleep 0.15
            fc_atspi wait-value --name 'Font size' --expected 6 >/dev/null

            fc_atspi click --name 'Font size' >/dev/null
            sleep 0.08
            for step in 1 2 3 4 5 6 7; do
                fc_key Page_Up
                sleep 0.06
            done
            fc_atspi wait-value --name 'Font size' --expected 72 >/dev/null
            sleep 0.15
            inc_info=$(fc_atspi find --name Increment --near-y "$(fc_stepper_y)")
            if "$python" -c 'import json, sys; d = json.loads(sys.argv[1]); raise SystemExit(0 if (not d["enabled"] or not d["sensitive"]) else 1)' "$inc_info"; then
                inc_atspi_disabled=yes
                printf 'Increment at max=72 reported disabled in AT-SPI: %s\n' "$inc_info"
            else
                printf 'Known: YARD#27 — AT-SPI kept Enabled|Sensitive on disabled Increment push button at max=72: %s; continuing to verify disabled opacity diff, click refusal, and all remaining checks.\n' "$inc_info"
            fi
            fc_atspi crop --name Increment --near-y "$(fc_stepper_y)" --out "$case_dir/inc-disabled.png" --scale 100 --pad 0 >/dev/null
            fc_check diff-images "$case_dir/inc-enabled.png" "$case_dir/inc-disabled.png" 10 'Increment disabled opacity at max=72'
            fc_atspi click --name Increment --near-y "$(fc_stepper_y)" >/dev/null
            sleep 0.15
            fc_atspi wait-value --name 'Font size' --expected 72 >/dev/null

            # Wheel over Font size must NOT change its value.
            info=$(fc_atspi find --name 'Font size')
            bx=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["x"])' "$info")
            by=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["y"])' "$info")
            bw=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["w"])' "$info")
            bh=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["h"])' "$info")
            timeout 5s xdotool mousemove $((bx + bw / 2)) $((by + bh / 2)) click --repeat 5 --delay 40 5
            sleep 0.2
            fc_atspi wait-value --name 'Font size' --expected 72 >/dev/null

            # Line height typing, commits, invalid revert, clamp, and decimal stepping (1.1, 1.2, 1.3).
            fc_atspi click --name 'Line height' >/dev/null
            sleep 0.1
            fc_key ctrl+a
            fc_type '2.5'
            fc_key Return
            fc_atspi wait-value --name 'Line height' --expected 2.5 >/dev/null

            fc_key ctrl+a
            fc_type 'qzNotNum'
            fc_key Tab
            fc_atspi wait-value --name 'Line height' --expected 2.5 >/dev/null

            fc_atspi click --name 'Line height' >/dev/null
            sleep 0.1
            fc_key ctrl+a
            fc_type '7,89'
            fc_key Tab
            fc_atspi wait-value --name 'Line height' --expected 2.5 >/dev/null

            fc_atspi click --name 'Line height' >/dev/null
            sleep 0.1
            fc_key ctrl+a
            fc_type '9'
            fc_key Tab
            fc_atspi wait-value --name 'Line height' --expected 3.0 >/dev/null

            fc_atspi click --name 'Line height' >/dev/null
            sleep 0.1
            fc_key ctrl+a
            fc_type '1'
            fc_key Return
            fc_atspi wait-value --name 'Line height' --expected 1.0 >/dev/null
            fc_key Up Up Up
            lh_info=$(fc_atspi wait-value --name 'Line height' --expected 1.3)
            printf 'Line height at 1.3 AT-SPI: %s\n' "$lh_info"
            fc_atspi crop --name 'Line height' --out "$case_dir/line-height-13.png" --scale 200 --pad 0 --ocr-prep >/dev/null
            lh_text=$("$python" -c 'import json, sys; t = json.loads(sys.argv[1]).get("text"); print("" if t is None else t)' "$lh_info")
            if [[ -n $lh_text ]]; then
                if [[ $lh_text != "1.3" ]]; then
                    printf "Expected Line height AT-SPI text '1.3' without float drift, got '%s'\n" "$lh_text" >&2
                    return 1
                fi
                printf "Verified Line height formatted AT-SPI text: '%s'\n" "$lh_text"
            else
                atspi_frame_ocr form-controls "$case_dir/line-height-13.png" crop --name 'Line height' --scale 200 --pad 0 --ocr-prep -- --psm 7 --whitelist '0123456789.' --present '1\.3' --absent '1\.3000'
            fi

            fc_check trace number-commits "$case_dir/home"
            fc_check trace no-leaks "$case_dir/home" 'qzNotNum' '7,89'

            if [[ $dec_atspi_disabled != yes || $inc_atspi_disabled != yes ]]; then
                printf 'AT-SPI failed to report disabled state on Font size stepper button(s) at bounds (decrement_disabled=%s, increment_disabled=%s); disabled opacity diff, absence of a step, and all other NumberField checks passed (known: YARD#27)\n' \
                    "$dec_atspi_disabled" "$inc_atspi_disabled" >&2
                return 1
            fi
            ;;

        fc-number-typed-stepping)
            fc_start 1
            trace form-controls-tour-init
            fc_atspi click --name 'Font size' >/dev/null
            fc_atspi wait-value --name 'Font size' --expected 14 >/dev/null
            # Typed text, action, expected value, Changed count. No Enter.
            while read -r typed action expected changes; do
                local before_step
                before_step=$(wc -l < "$case_dir/home/logs/lifecycle.jsonl")
                if [[ $typed != keep ]]; then
                    fc_key ctrl+a
                    fc_type "$typed"
                fi
                if [[ $action == native ]]; then
                    fc_atspi step --name 'Font size' >/dev/null
                else
                    fc_key Up
                fi
                fc_atspi wait-value --name 'Font size' --expected "$expected" >/dev/null
                atspi_frame_ocr form-controls "$case_dir/typed-step-$expected-$typed.png" crop --name 'Font size' --scale 200 --pad 4 -- --present "(?<![0-9])$expected(?![0-9])"
                fc_check trace typed-step "$case_dir/home" "$before_step" "$changes"
            done < <(printf '%s\n' '13 key 14 0' '20.4 native 21 1' '70 key 71 1' '99 key 72 1' 'keep key 72 0' '20 native 21 1')
            ;;
        fc-sliders)
            fc_start 1
            trace form-controls-tour-init

            info=$(fc_atspi wait-value --name Volume --expected 50)
            fc_assert_json "$info" 'd["min"] == 0 and d["max"] == 100'
            info=$(fc_atspi wait-value --name 'Disabled slider' --expected 25)
            fc_assert_json "$info" 'not d["enabled"] or not d["sensitive"]'

            # Focus Volume by tabbing from Line height.
            fc_atspi click --name 'Line height' >/dev/null
            sleep 0.1
            fc_key Tab
            fc_atspi wait-focus --name Volume >/dev/null

            fc_key Right
            fc_atspi wait-value --name Volume --expected 51 >/dev/null
            fc_key Left
            fc_atspi wait-value --name Volume --expected 50 >/dev/null
            fc_key Page_Up
            fc_atspi wait-value --name Volume --expected 60 >/dev/null
            fc_key Page_Down
            fc_atspi wait-value --name Volume --expected 50 >/dev/null

            # Drag from the centred thumb, then move left with the button up.
            local before released moved
            info=$(fc_atspi visible --name Volume)
            read -r before bx bw cy < <("$python" -c 'import json,sys
d=json.loads(sys.argv[1]); b=d["bounds"]
print(d["value"], b["x"], b["w"], b["y"] + b["h"] // 2)' "$info")
            fc_drag $((bx + bw / 2)) "$cy" $((bx + bw * 4 / 5)) "$cy"
            sleep 0.2
            released=$(fc_atspi find --name Volume | "$python" -c 'import json,sys; print(json.load(sys.stdin)["value"])')
            timeout 5s xdotool mousemove $((bx + bw / 5)) "$cy"
            sleep 0.3
            moved=$(fc_atspi find --name Volume | "$python" -c 'import json,sys; print(json.load(sys.stdin)["value"])')
            fc_check thumb-drag "$before" "$released" "$moved"

            fc_key Home
            fc_atspi wait-value --name Volume --expected 0 >/dev/null
            sleep 0.15
            fc_atspi crop --name Volume --out "$case_dir/slider-min.png" --scale 100 >/dev/null

            fc_key End
            fc_atspi wait-value --name Volume --expected 100 >/dev/null
            sleep 0.15
            fc_atspi crop --name Volume --out "$case_dir/slider-max.png" --scale 100 >/dev/null
            fc_check diff-images "$case_dir/slider-min.png" "$case_dir/slider-max.png" 40 'Slider 0 vs 100'

            # Space must do nothing on Slider.
            fc_key space
            sleep 0.15
            fc_atspi wait-value --name Volume --expected 100 >/dev/null

            # Drag track to left (~20%) then past right end (+40px outside track -> clamps at 100).
            info=$(fc_atspi find --name Volume)
            bx=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["x"])' "$info")
            by=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["y"])' "$info")
            bw=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["w"])' "$info")
            bh=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["h"])' "$info")
            cy=$((by + bh / 2))
            fc_drag $((bx + bw / 2)) "$cy" $((bx + bw / 5)) "$cy"
            sleep 0.2
            info=$(fc_atspi find --name Volume)
            fc_assert_json "$info" 'd["value"] is not None and d["value"] < 40'
            fc_drag $((bx + bw / 5)) "$cy" $((bx + bw + 40)) "$cy"
            fc_atspi wait-value --name Volume --expected 100 >/dev/null
            trace form-control-change --field control=slider --message 'reporting form control change'

            # Disabled slider ignores click and drag.
            info=$(fc_atspi find --name 'Disabled slider')
            bx=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["x"])' "$info")
            by=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["y"])' "$info")
            bw=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["w"])' "$info")
            bh=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["h"])' "$info")
            cy=$((by + bh / 2))
            fc_drag $((bx + bw / 4)) "$cy" $((bx + bw * 3 / 4)) "$cy"
            sleep 0.2
            fc_atspi wait-value --name 'Disabled slider' --expected 25 >/dev/null
            fc_check trace no-disabled-change "$case_dir/home"
            ;;

        *)
            printf 'Unknown form-controls case %s\n' "$case_name" >&2
            return 1
            ;;
    esac
    if [[ -n ${app_pid:-} ]]; then
        timeout 5s xdotool windowactivate --sync "$yard_window" || true
        fc_key alt+F4 || true
        wait_until 15 fc_exited
        wait "$app_pid" || true
        app_pid=''
    fi
}

prepare_case() {
    run_case "$case_name" fc_case
}
