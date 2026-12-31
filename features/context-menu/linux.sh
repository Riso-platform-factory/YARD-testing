# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

cm_atspi() {
    timeout 16s "$python" "$feature_root/context-menu/linux-atspi.py" "$@" --pid "$app_pid"
}

cm_check() {
    "$python" "$feature_root/context-menu/checks.py" "$@"
}

cm_key() {
    timeout 5s xdotool key --clearmodifiers "$@"
}

cm_type() {
    timeout 8s xdotool type --delay 30 --clearmodifiers "$1"
}

cm_move_click() {
    local btn=$1 x=$2 y=$3
    timeout 5s xdotool mousemove -- "$x" "$y" click "$btn"
}

cm_move() {
    local x=$1 y=$2
    timeout 5s xdotool mousemove -- "$x" "$y"
}

cm_start() {
    local enabled=${1:-}
    if [[ -n $enabled ]]; then
        export "$tour_variable=$enabled"
    else
        unset "$tour_variable"
    fi
    start_app
}

cm_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

cm_close_clean() {
    if [[ -z ${app_pid:-} ]]; then return 0; fi
    timeout 5s xdotool windowactivate --sync "$yard_window" || true
    cm_key alt+F4 || true
    wait_until 15 cm_exited
    wait "$app_pid" || true
    app_pid=''
}

cm_json_field() {
    "$python" -c 'import json, sys; v = json.loads(sys.argv[1]);
for k in sys.argv[2].split("."):
    v = v[k]
print(v)' "$1" "$2"
}

cm_tab_to_target() {
    local target_name=$1 target_role=${2:-} step info
    for step in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16; do
        cm_key Tab
        sleep 0.08
        info=$(cm_atspi focus --timeout 2) || continue
        if "$python" -c 'import json,sys; d=json.loads(sys.argv[1]); raise SystemExit(0 if d["name"]==sys.argv[2] and (not sys.argv[3] or d["role"]==sys.argv[3]) else 1)' "$info" "$target_name" "$target_role"; then
            printf '%s\n' "$info"
            return 0
        fi
    done
    printf 'Failed to Tab to %s (role=%s); last focus=%s\n' "$target_name" "$target_role" "${info:-none}" >&2
    return 1
}

cm_ocr_last_event() {
    local image=$1 pattern=$2
    atspi_frame_ocr context-menu "$case_dir/$image.png" crop --name 'Multi-line text' --scale 200 --below 48 --ocr-prep -- --psm 6 --present "$pattern"
}

cm_wait_last_event() {
    local image=$1 pattern=$2
    cm_ocr_last_event "$image" "$pattern"
}

cm_ocr_field() {
    local name=$1 image=$2
    shift 2
    atspi_frame_ocr context-menu "$case_dir/$image.png" crop --name "$name" --scale 200 --pad 0 --ocr-prep -- --psm 6 "$@"
}

cm_wait_field_ocr() {
    local name=$1 image=$2
    shift 2
    cm_ocr_field "$name" "$image" "$@"
}

cm_assert_menu_item() {
    local menu_json=$1 item_name=$2 expr=$3 desc=$4
    "$python" -c '
import json, sys
menu = json.loads(sys.argv[1])
name, expr, desc = sys.argv[2], sys.argv[3], sys.argv[4]
item = next((it for it in menu["items"] if it["name"] == name), None)
if item is None:
    names = [it["name"] for it in menu["items"]]
    raise SystemExit(f"{desc}: menu item {name!r} not found in {names}")
if not eval(expr, {"__builtins__": {}}, {"it": item}):
    raise SystemExit(f"{desc}: item {name!r} failed {expr}; actual={item}")
print(f"Verified menu item {name!r}: {desc}")
' "$menu_json" "$item_name" "$expr" "$desc"
}

cm_build_placement_spec() {
    "$python" -c '
import json, sys
mode = sys.argv[1]
win = json.loads(sys.argv[2])
extra = json.loads(sys.argv[3])
spec = {"mode": mode, "origin": {"x": 0, "y": 0}, "window": win}
spec.update(extra)
print(json.dumps(spec))
' "$1" "$2" "$3"
}

cm_case() {
    local win_box target_info actions_info preview_info field_info area_info menu_info sub_info
    local focus_info target_id preview_id input_id share_info date_info mail_info
    local bx by bw bh wx wy ww wh px py park_x park_y out_x out_y spec_json
    local del_info del_atspi_disabled

    case "$case_name" in
        cm-inactive)
            cm_start ''
            sleep 0.4
            cm_atspi absent --name 'File actions' >/dev/null
            cm_atspi absent --name 'Actions' >/dev/null
            cm_atspi absent --name 'Preview' --role 'push button' >/dev/null
            cm_atspi absent --name 'Single-line text' >/dev/null
            cm_atspi absent --name 'Multi-line text' >/dev/null
            shot inactive
            cm_check trace inactive "$case_dir/home"
            cm_close_clean
            ;;

        cm-open-and-placement)
            cm_start 1
            trace context-menu-tour-init

            win_box=$(cm_atspi window-box)
            target_info=$(cm_atspi find --name 'File actions' --role 'push button')
            actions_info=$(cm_atspi find --name 'Actions' --role 'push button')
            wx=$(cm_json_field "$win_box" x)
            wy=$(cm_json_field "$win_box" y)
            ww=$(cm_json_field "$win_box" w)
            wh=$(cm_json_field "$win_box" h)
            bx=$(cm_json_field "$target_info" bounds.x)
            by=$(cm_json_field "$target_info" bounds.y)
            bw=$(cm_json_field "$target_info" bounds.w)
            bh=$(cm_json_field "$target_info" bounds.h)

            # 1. Right-click target near left: opens at pointer (right & below), never under it.
            px=$((bx + 80))
            py=$((by + bh / 2))
            cm_move "$px" "$py"
            sleep 0.1
            shot before-rclick
            cm_move_click 3 "$px" "$py"
            trace menu-open --field id=context-menu --field via=pointer
            menu_info=$(cm_atspi find-menu --contains Rename)
            sleep 0.15
            shot after-rclick
            spec_json=$(cm_build_placement_spec pointer-right-below "$win_box" \
                "{\"pointer\":{\"x\":$px,\"y\":$py},\"a11y_menu\":$(printf '%s' "$menu_info" | "$python" -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["items_bounds"]))')}")
            cm_check placement "$case_dir/before-rclick.png" "$case_dir/after-rclick.png" "$spec_json"
            # Pointer open starts with no row highlighted: Enter and Right do nothing; Down selects first row.
            "$python" -c 'import json,sys; m=json.loads(sys.argv[1]); bad=[it["name"] for it in m["items"] if it["focused"]]; assert not bad, f"expected no row focused after pointer open, got {bad}"' "$menu_info"
            cm_key Return
            cm_atspi find-menu --contains Rename >/dev/null
            cm_check trace menu-run-count "$case_dir/home" 0
            cm_key Right
            cm_atspi find-menu --contains Rename >/dev/null
            cm_atspi menu-absent --contains Mail >/dev/null
            cm_key Down
            cm_atspi wait-focus --name Rename >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # 2. Right-click target near right window edge: flips LEFT of pointer, stays inside margin.
            px=$((bx + bw - 30))
            py=$((by + bh / 2))
            cm_move "$px" "$py"
            sleep 0.1
            shot before-rclick-edge
            cm_move_click 3 "$px" "$py"
            trace menu-open --field id=context-menu --field via=pointer --minimum 2
            menu_info=$(cm_atspi find-menu --contains Rename)
            sleep 0.15
            shot after-rclick-edge
            spec_json=$(cm_build_placement_spec pointer-flip-left "$win_box" \
                "{\"pointer\":{\"x\":$px,\"y\":$py},\"a11y_menu\":$(printf '%s' "$menu_info" | "$python" -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["items_bounds"]))')}")
            cm_check placement "$case_dir/before-rclick-edge.png" "$case_dir/after-rclick-edge.png" "$spec_json"
            "$python" -c 'import json,sys; m=json.loads(sys.argv[1]); bad=[it["name"] for it in m["items"] if it["focused"]]; assert not bad, f"expected no row focused after edge pointer open, got {bad}"' "$menu_info"
            cm_key Up
            cm_atspi wait-focus --name Share >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # 3. Keyboard open on File actions: Shift+F10 and Menu key open at target corner with Rename selected.
            focus_info=$(cm_tab_to_target 'File actions' 'push button')
            park_x=$((wx + ww - 60))
            park_y=$((wy + wh - 60))
            cm_move "$park_x" "$park_y"
            sleep 0.1
            shot before-kbd-open
            cm_key Shift+F10
            trace menu-open --field id=context-menu --field via=keyboard
            menu_info=$(cm_atspi find-menu --contains Rename)
            cm_atspi wait-focus --name Rename >/dev/null
            sleep 0.15
            shot after-kbd-open
            spec_json=$(cm_build_placement_spec keyboard-target "$win_box" \
                "{\"trigger\":$(printf '%s' "$target_info" | "$python" -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["bounds"]))'),\"parked_pointer\":{\"x\":$park_x,\"y\":$park_y}}")
            cm_check placement "$case_dir/before-kbd-open.png" "$case_dir/after-kbd-open.png" "$spec_json"
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # Menu key (XK_Menu) opens the same menu via=keyboard.
            cm_key Menu
            trace menu-open --field id=context-menu --field via=keyboard --minimum 2
            cm_atspi find-menu --contains Rename >/dev/null
            cm_atspi wait-focus --name Rename >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # 4. Menu button Actions: click opens under button, second click toggles closed, Enter/Space/Down open it.
            cm_move "$park_x" "$park_y"
            sleep 0.1
            shot before-menubutton
            cm_atspi click --name Actions --role 'push button' >/dev/null
            trace menu-open --field id=context-tour-menu --field via=button
            menu_info=$(cm_atspi find-menu --contains Rename)
            sleep 0.15
            shot after-menubutton
            spec_json=$(cm_build_placement_spec below-trigger "$win_box" \
                "{\"trigger\":$(printf '%s' "$actions_info" | "$python" -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["bounds"]))')}")
            cm_check placement "$case_dir/before-menubutton.png" "$case_dir/after-menubutton.png" "$spec_json"
            "$python" -c 'import json,sys; m=json.loads(sys.argv[1]); bad=[it["name"] for it in m["items"] if it["focused"]]; assert not bad, f"expected no row focused after pointer button open, got {bad}"' "$menu_info"

            # Second click closes it (toggle).
            cm_atspi click --name Actions --role 'push button' >/dev/null
            cm_atspi menu-absent >/dev/null
            cm_check trace closed-menu "$case_dir/home" toggle 1

            # Focus Actions via keyboard and open with Enter, Space, Down (each selects first row).
            cm_tab_to_target Actions 'push button' >/dev/null
            cm_key Return
            trace menu-open --field id=context-tour-menu --field via=button --minimum 2
            cm_atspi find-menu --contains Rename >/dev/null
            cm_atspi wait-focus --name Rename >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            cm_key space
            trace menu-open --field id=context-tour-menu --field via=button --minimum 3
            cm_atspi find-menu --contains Rename >/dev/null
            cm_atspi wait-focus --name Rename >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            cm_key Down
            trace menu-open --field id=context-tour-menu --field via=button --minimum 4
            cm_atspi find-menu --contains Rename >/dev/null
            cm_atspi wait-focus --name Rename >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # 5. Bottom-edge vertical flip: shorten window so Multi-line text sits near bottom edge, then right-click.
            area_info=$(cm_atspi find --name 'Multi-line text')
            local ay ah target_h
            ay=$(cm_json_field "$area_info" bounds.y)
            ah=$(cm_json_field "$area_info" bounds.h)
            target_h=$(( ay - wy + ah + 36 ))
            if (( target_h < 320 )); then target_h=320; fi
            timeout 5s xdotool windowsize "$yard_window" 960 "$target_h"
            local resize_deadline=$((SECONDS + 4))
            while (( SECONDS < resize_deadline )); do
                win_box=$(cm_atspi window-box)
                wh=$(cm_json_field "$win_box" h)
                if (( wh <= target_h + 40 )); then break; fi
                sleep 0.1
            done
            sleep 0.2
            win_box=$(cm_atspi window-box)
            wh=$(cm_json_field "$win_box" h)
            if (( wh > target_h + 40 )); then
                printf 'Window did not resize near target height %s; actual win_box=%s\n' "$target_h" "$win_box" >&2
                return 1
            fi
            area_info=$(cm_atspi find --name 'Multi-line text')
            px=$(( $(cm_json_field "$area_info" bounds.x) + 80 ))
            py=$(( $(cm_json_field "$area_info" bounds.y) + $(cm_json_field "$area_info" bounds.h) - 10 ))
            cm_move "$px" "$py"
            sleep 0.1
            shot before-bottom-flip
            cm_move_click 3 "$px" "$py"
            trace menu-open --field id=text-context-menu --field via=pointer
            menu_info=$(cm_atspi find-menu --contains Paste)
            sleep 0.15
            shot after-bottom-flip
            spec_json=$(cm_build_placement_spec pointer-flip-above "$win_box" \
                "{\"pointer\":{\"x\":$px,\"y\":$py},\"min_height\":120,\"a11y_menu\":$(printf '%s' "$menu_info" | "$python" -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["items_bounds"]))')}")
            cm_check placement "$case_dir/before-bottom-flip.png" "$case_dir/after-bottom-flip.png" "$spec_json"
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            cm_close_clean
            ;;

        cm-keys-run-submenu)
            cm_start 1
            trace context-menu-tour-init

            # Verify initial last-event label.
            cm_wait_last_event last-initial 'No menu event'

            # Tab to File actions and snapshot focus identity.
            focus_info=$(cm_tab_to_target 'File actions' 'push button')
            target_id=$(cm_json_field "$focus_info" identity)

            # Open menu with Shift+F10: Rename selected.
            cm_key Shift+F10
            cm_atspi find-menu --contains Rename >/dev/null
            cm_atspi wait-focus --name Rename >/dev/null

            # Keys: Down skips Delete, separator, Sort by header -> Name -> Date -> Share -> wraps to Rename.
            cm_key Down
            cm_atspi wait-focus --name Name >/dev/null
            cm_key Down
            cm_atspi wait-focus --name Date >/dev/null
            cm_key Down
            cm_atspi wait-focus --name Share >/dev/null
            cm_key Down
            cm_atspi wait-focus --name Rename >/dev/null

            # Up wraps to Share; Home -> Rename; End -> Share; typing 'd' -> Date.
            cm_key Up
            cm_atspi wait-focus --name Share >/dev/null
            cm_key Home
            cm_atspi wait-focus --name Rename >/dev/null
            cm_key End
            cm_atspi wait-focus --name Share >/dev/null
            cm_key d
            cm_atspi wait-focus --name Date >/dev/null

            # Run Date with Enter: closes, returns focus to target, updates last event, logs menu-run item=5.
            cm_key Return
            cm_atspi menu-absent >/dev/null
            cm_atspi wait-focus --identity "$target_id" >/dev/null
            trace menu-run --field id=context-menu --field item=5
            cm_wait_last_event last-date 'Sorted by date'

            # Reopen: Date is checked, Name is unchecked; select Name and run it.
            cm_key Shift+F10
            menu_info=$(cm_atspi find-menu --contains Rename)
            cm_assert_menu_item "$menu_info" Date 'it["checked"] is True' 'Date checked after running Date'
            cm_assert_menu_item "$menu_info" Name 'it["checked"] is False' 'Name unchecked after running Date'
            cm_key Down
            cm_atspi wait-focus --name Name >/dev/null
            cm_key Return
            cm_atspi menu-absent >/dev/null
            cm_atspi wait-focus --identity "$target_id" >/dev/null
            trace menu-run --field id=context-menu --field item=4
            cm_wait_last_event last-name 'Sorted by name'

            # Reopen and verify check mark moved back to Name; run Rename (item=0) in target focus context.
            cm_key Shift+F10
            menu_info=$(cm_atspi find-menu --contains Rename)
            cm_assert_menu_item "$menu_info" Name 'it["checked"] is True' 'Name checked again'
            cm_assert_menu_item "$menu_info" Date 'it["checked"] is False' 'Date unchecked again'
            cm_atspi wait-focus --name Rename >/dev/null
            cm_key Return
            cm_atspi menu-absent >/dev/null
            cm_atspi wait-focus --identity "$target_id" >/dev/null
            trace menu-run --field id=context-menu --field item=0
            cm_wait_last_event last-renamed 'Renamed'

            # Submenu via keyboard: End -> Share, Right opens submenu focusing Mail, Left closes back to Share.
            cm_key Shift+F10
            cm_atspi find-menu --contains Rename >/dev/null
            cm_key End
            cm_atspi wait-focus --name Share >/dev/null
            cm_key Right
            cm_atspi find-menu --contains Mail >/dev/null
            cm_atspi wait-focus --name Mail >/dev/null
            cm_key Left
            cm_atspi menu-absent --contains Mail >/dev/null
            cm_atspi wait-focus --name Share >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # Submenu via hover + diagonal move across Date to Mail -> click Mail -> "Shared by mail".
            target_info=$(cm_atspi find --name 'File actions' --role 'push button')
            bx=$(cm_json_field "$target_info" bounds.x)
            by=$(cm_json_field "$target_info" bounds.y)
            bh=$(cm_json_field "$target_info" bounds.h)
            cm_move_click 3 $((bx + 80)) $((by + bh / 2))
            cm_atspi find-menu --contains Share >/dev/null
            cm_atspi hover --name Share --role 'menu item' >/dev/null
            sleep 0.25
            sub_info=$(cm_atspi find-menu --contains Mail)
            shot submenu-hover
            share_info=$(cm_atspi find --name Share --role 'menu item')
            date_info=$(cm_atspi find --name Date --role 'check menu item')
            mail_info=$(cm_atspi find --name Mail --role 'menu item')
            local pts_json
            pts_json=$("$python" -c '
import json, sys
s = json.loads(sys.argv[1])["bounds"]
d = json.loads(sys.argv[2])["bounds"]
m = json.loads(sys.argv[3])["bounds"]
pts = [
    [s["x"] + s["w"] // 2, s["y"] + s["h"] // 2],
    [d["x"] + (d["w"] * 3) // 4, d["y"] + d["h"] // 2],
    [m["x"] + m["w"] // 2, m["y"] + m["h"] // 2],
]
print(json.dumps(pts))
' "$share_info" "$date_info" "$mail_info")
            cm_atspi move-seq --points "$pts_json" --step-ms 25 >/dev/null
            # Wait longer than the 150ms close timer to confirm diagonal entry kept submenu open.
            sleep 0.22
            cm_atspi find-menu --contains Mail >/dev/null
            cm_atspi click --name Mail --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            trace menu-run --field id=context-menu --field item=0 --minimum 2
            cm_wait_last_event last-shared 'Shared by mail'

            # Verify menu-run never logged item labels.
            cm_check trace menu-run-no-labels "$case_dir/home" Rename Delete Name Date Share Mail
            cm_close_clean
            ;;

        cm-closing-and-focus)
            cm_start 1
            trace context-menu-tour-init

            focus_info=$(cm_tab_to_target 'File actions' 'push button')
            target_id=$(cm_json_field "$focus_info" identity)

            # Escape closes menu and returns focus to target_id.
            cm_key Shift+F10
            cm_atspi find-menu --contains Rename >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null
            cm_atspi wait-focus --identity "$target_id" >/dev/null
            cm_check trace closed-menu "$case_dir/home" escape 1

            # Tab closes menu and returns focus to target_id.
            cm_key Shift+F10
            cm_atspi find-menu --contains Rename >/dev/null
            cm_key Tab
            cm_atspi menu-absent >/dev/null
            cm_atspi wait-focus --identity "$target_id" >/dev/null
            cm_check trace closed-menu "$case_dir/home" tab 1

            # Shift+Tab closes menu and returns focus to target_id.
            cm_key Shift+F10
            cm_atspi find-menu --contains Rename >/dev/null
            cm_key shift+Tab
            cm_atspi menu-absent >/dev/null
            cm_atspi wait-focus --identity "$target_id" >/dev/null
            cm_check trace closed-menu "$case_dir/home" tab 2

            # Running an item returns focus to target_id.
            cm_key Shift+F10
            cm_atspi find-menu --contains Rename >/dev/null
            cm_key Return
            cm_atspi menu-absent >/dev/null
            cm_atspi wait-focus --identity "$target_id" >/dev/null
            cm_check trace closed-menu "$case_dir/home" run 1

            # F6 moves focus off the menu and closes it (reason=focus-out).
            cm_key Shift+F10
            cm_atspi find-menu --contains Rename >/dev/null
            cm_key F6
            cm_atspi menu-absent >/dev/null
            cm_check trace closed-menu "$case_dir/home" focus-out 1

            # Click outside closes menu AND reaches what was clicked (Single-line text takes focus).
            focus_info=$(cm_tab_to_target 'File actions' 'push button')
            target_id=$(cm_json_field "$focus_info" identity)
            cm_key Shift+F10
            menu_info=$(cm_atspi find-menu --contains Rename)
            field_info=$(cm_atspi find --name 'Single-line text')
            # Click Single-line text far to the right of the open menu so we don't hit the menu.
            local fx fy fw fh click_x click_y
            fx=$(cm_json_field "$field_info" bounds.x)
            fy=$(cm_json_field "$field_info" bounds.y)
            fw=$(cm_json_field "$field_info" bounds.w)
            fh=$(cm_json_field "$field_info" bounds.h)
            click_x=$((fx + fw - 40))
            click_y=$((fy + fh / 2))
            cm_move_click 1 "$click_x" "$click_y"
            cm_atspi menu-absent >/dev/null
            cm_atspi wait-focus --name 'Single-line text' >/dev/null
            cm_check trace closed-menu "$case_dir/home" outside 1

            cm_close_clean
            ;;

        cm-popover-and-overlays)
            cm_start 1
            trace context-menu-tour-init

            win_box=$(cm_atspi window-box)
            wx=$(cm_json_field "$win_box" x)
            wy=$(cm_json_field "$win_box" y)
            ww=$(cm_json_field "$win_box" w)
            preview_info=$(cm_atspi find --name Preview --role 'push button')
            # Tab to Preview to snapshot its focus identity reliably.
            focus_info=$(cm_tab_to_target Preview 'push button')
            preview_id=$(cm_json_field "$focus_info" identity)

            # 1. Popover: open, verify >= 200px wide & placeholder, Tab in, type, press Done -> focus returns.
            shot before-popover
            cm_atspi click --name Preview --role 'push button' >/dev/null
            trace popover-open --field id=context-tour-popover
            local dlg_info dlg_w
            dlg_info=$(cm_atspi find --name Preview --role dialog)
            dlg_w=$(cm_json_field "$dlg_info" bounds.w)
            if (( dlg_w < 200 )); then
                printf 'Expected Preview popover width >= 200px, got %s (%s)\n' "$dlg_w" "$dlg_info" >&2
                return 1
            fi
            sleep 0.15
            shot after-popover
            spec_json=$(cm_build_placement_spec popover "$win_box" \
                "{\"trigger\":$(printf '%s' "$preview_info" | "$python" -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["bounds"]))'),\"min_width\":190,\"min_height\":40,\"min_row_px\":140,\"min_col_px\":25}")
            cm_check placement "$case_dir/before-popover.png" "$case_dir/after-popover.png" "$spec_json"
            cm_wait_field_ocr 'Preview text' popover-placeholder --present '\b\S?review text\b'

            cm_key Tab
            cm_atspi wait-focus --name 'Preview text' >/dev/null
            cm_type 'popcheck'
            sleep 0.1
            cm_atspi click --name Done --role 'push button' >/dev/null
            cm_atspi absent --name Preview --role dialog >/dev/null
            cm_atspi wait-focus --identity "$preview_id" >/dev/null

            # Open again, Escape closes and returns focus to Preview.
            cm_atspi click --name Preview --role 'push button' >/dev/null
            cm_atspi find --name Preview --role dialog >/dev/null
            cm_key Escape
            cm_atspi absent --name Preview --role dialog >/dev/null
            cm_atspi wait-focus --identity "$preview_id" >/dev/null
            cm_check trace closed-popover "$case_dir/home" escape 1

            # Open again, Tab past Done closes popover (focus-out).
            cm_atspi click --name Preview --role 'push button' >/dev/null
            cm_atspi find --name Preview --role dialog >/dev/null
            cm_key Tab
            cm_atspi wait-focus --name 'Preview text' >/dev/null
            cm_key Tab
            cm_atspi wait-focus --name Done --role 'push button' >/dev/null
            cm_key Tab
            cm_atspi absent --name Preview --role dialog >/dev/null
            cm_check trace closed-popover "$case_dir/home" focus-out 1

            # 2. Menu above a popover: open Preview, type & select, right-click -> Copy, Escape, outside click.
            cm_atspi click --name Preview --role 'push button' >/dev/null
            cm_atspi find --name Preview --role dialog >/dev/null
            cm_key Tab
            focus_info=$(cm_atspi wait-focus --name 'Preview text')
            input_id=$(cm_json_field "$focus_info" identity)
            cm_type 'popcopy'
            sleep 0.1
            cm_key ctrl+a
            sleep 0.1
            local inp_info ix iy ih
            inp_info=$(cm_atspi find --name 'Preview text')
            ix=$(cm_json_field "$inp_info" bounds.x)
            iy=$(cm_json_field "$inp_info" bounds.y)
            ih=$(cm_json_field "$inp_info" bounds.h)
            cm_move_click 3 $((ix + 18)) $((iy + ih / 2))
            trace menu-open --field id=text-context-menu --field via=pointer
            cm_atspi find-menu --contains Copy >/dev/null
            # Popover stays open under the menu.
            cm_atspi find --name Preview --role dialog >/dev/null
            shot menu-above-popover

            # Run Copy: menu closes, popover stays open and keeps its text.
            cm_atspi click --name Copy --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            trace menu-run --field id=text-context-menu --field item=3
            cm_atspi find --name Preview --role dialog >/dev/null
            cm_wait_field_ocr 'Preview text' popover-kept-text --present 'popcopy'

            # Open menu again, press Escape: ONLY menu closes, popover stays open, focus back in Preview text.
            cm_key Shift+F10
            cm_atspi find-menu --contains Copy >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null
            cm_atspi find --name Preview --role dialog >/dev/null
            cm_atspi wait-focus --identity "$input_id" >/dev/null

            # Open menu again, then click outside BOTH menu and popover -> both close.
            cm_key Shift+F10
            cm_atspi find-menu --contains Copy >/dev/null
            out_x=$((wx + ww - 30))
            out_y=$((wy + 60))
            cm_move_click 1 "$out_x" "$out_y"
            cm_atspi menu-absent >/dev/null
            cm_atspi absent --name Preview --role dialog >/dev/null

            # Prove Copy from Preview text actually placed 'popcopy' on clipboard.
            cm_atspi click --name 'Single-line text' >/dev/null
            sleep 0.1
            cm_key ctrl+v
            cm_wait_field_ocr 'Single-line text' pasted-from-popover --present 'popcopy'

            # 3. One overlay: open menu -> click Preview -> menu closes, popover opens; then right-click target -> popover closes, menu opens.
            cm_atspi click --name Actions --role 'push button' >/dev/null
            cm_atspi find-menu --contains Rename >/dev/null
            cm_atspi click --name Preview --role 'push button' >/dev/null
            cm_atspi menu-absent >/dev/null
            cm_atspi find --name Preview --role dialog >/dev/null
            target_info=$(cm_atspi find --name 'File actions' --role 'push button')
            bx=$(cm_json_field "$target_info" bounds.x)
            by=$(cm_json_field "$target_info" bounds.y)
            bh=$(cm_json_field "$target_info" bounds.h)
            cm_move_click 3 $((bx + 80)) $((by + bh / 2))
            cm_atspi absent --name Preview --role dialog >/dev/null
            cm_atspi find-menu --contains Rename >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # Privacy: typed text must never appear in logs.
            cm_check trace no-leaks "$case_dir/home" popcheck popcopy
            cm_close_clean
            ;;

        cm-text-menu)
            cm_start 1
            trace context-menu-tour-init

            # Record AT-SPI EditableText status (known: YARD#25).
            cm_atspi audit-text-a11y --name 'Single-line text'
            cm_atspi audit-text-a11y --name 'Multi-line text'

            win_box=$(cm_atspi window-box)
            field_info=$(cm_atspi find --name 'Single-line text')
            local fx fy fw fh
            fx=$(cm_json_field "$field_info" bounds.x)
            fy=$(cm_json_field "$field_info" bounds.y)
            fw=$(cm_json_field "$field_info" bounds.w)
            fh=$(cm_json_field "$field_info" bounds.h)

            # 1. Text menu states on empty field (nothing to undo):
            # Undo, Redo, Cut, Copy, Select All disabled (n_actions == 0); Paste enabled (n_actions == 1).
            cm_move_click 3 $((fx + 20)) $((fy + fh / 2))
            trace menu-open --field id=text-context-menu --field via=pointer
            menu_info=$(cm_atspi find-menu --contains Paste)
            local item_label
            for item_label in Undo Redo Cut Copy 'Select All'; do
                cm_assert_menu_item "$menu_info" "$item_label" 'it["n_actions"] == 0' 'disabled on empty field (no click action)'
            done
            cm_assert_menu_item "$menu_info" Paste 'it["n_actions"] == 1' 'enabled on empty field'
            # Clicking disabled Cut must do nothing and leave menu open.
            cm_atspi click --name Cut --role 'menu item' >/dev/null
            sleep 0.1
            cm_atspi find-menu --contains Paste >/dev/null
            cm_check trace menu-run-count "$case_dir/home" 0
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # 2. Single-line text: right-click inside vs outside selection, Cut, Undo, Select All, Copy, Paste.
            cm_atspi click --name 'Single-line text' >/dev/null
            sleep 0.1
            cm_type 'amberquartz copperstone'
            sleep 0.15
            cm_key Home
            cm_key ctrl+shift+Right
            sleep 0.1

            # Right-click INSIDE selected 'amberquartz': keeps selection, Cut & Copy enabled.
            cm_move_click 3 $((fx + 24)) $((fy + fh / 2))
            menu_info=$(cm_atspi find-menu --contains Cut)
            cm_assert_menu_item "$menu_info" Cut 'it["n_actions"] == 1' 'Cut enabled inside selection'
            cm_assert_menu_item "$menu_info" Copy 'it["n_actions"] == 1' 'Copy enabled inside selection'
            cm_assert_menu_item "$menu_info" 'Select All' 'it["n_actions"] == 1' 'Select All enabled'

            # Run Cut (item=2): 'amberquartz' removed, 'copperstone' remains.
            cm_atspi click --name Cut --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            trace menu-run --field id=text-context-menu --field item=2
            cm_wait_field_ocr 'Single-line text' single-after-cut --present 'copperstone' --absent 'amberquartz'

            # Run Undo (item=0): 'amberquartz copperstone' restored.
            cm_move_click 3 $((fx + 24)) $((fy + fh / 2))
            menu_info=$(cm_atspi find-menu --contains Undo)
            cm_assert_menu_item "$menu_info" Undo 'it["n_actions"] == 1' 'Undo enabled after Cut'
            cm_atspi click --name Undo --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            trace menu-run --field id=text-context-menu --field item=0
            cm_wait_field_ocr 'Single-line text' single-after-undo --present 'amberquartz' --present 'copperstone'

            # Re-select 'amberquartz', then right-click OUTSIDE selection (over 'copperstone'):
            # caret moves there and Cut & Copy turn disabled.
            cm_key Home
            cm_key ctrl+shift+Right
            sleep 0.1
            cm_move_click 3 $((fx + 140)) $((fy + fh / 2))
            menu_info=$(cm_atspi find-menu --contains Paste)
            cm_assert_menu_item "$menu_info" Cut 'it["n_actions"] == 0' 'Cut disabled outside selection'
            cm_assert_menu_item "$menu_info" Copy 'it["n_actions"] == 0' 'Copy disabled outside selection'
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # Select All (item=5) -> Paste (item=4) replaces with clipboard ('amberquartz' from earlier Cut).
            cm_move_click 3 $((fx + 24)) $((fy + fh / 2))
            cm_atspi find-menu --contains 'Select All' >/dev/null
            cm_atspi click --name 'Select All' --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            trace menu-run --field id=text-context-menu --field item=5
            cm_key Shift+F10
            menu_info=$(cm_atspi find-menu --contains Paste)
            cm_assert_menu_item "$menu_info" Cut 'it["n_actions"] == 1' 'Cut enabled after Select All'
            cm_atspi click --name Paste --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            trace menu-run --field id=text-context-menu --field item=4
            cm_wait_field_ocr 'Single-line text' single-after-paste --present 'amberquartz' --absent 'copperstone'

            # 3. Field padding: right-click LEFT and RIGHT padding with selection clears selection and Paste inserts at start / end.
            cm_key ctrl+a
            cm_key BackSpace
            cm_type 'MARK'
            cm_key ctrl+a
            cm_key ctrl+c
            sleep 0.1
            cm_type 'center'
            cm_key ctrl+a
            sleep 0.1

            # Left padding (4px left of TextInput inside TextField's 8px px_2 padding).
            cm_move_click 3 $((fx - 4)) $((fy + fh / 2))
            menu_info=$(cm_atspi find-menu --contains Paste)
            cm_assert_menu_item "$menu_info" Cut 'it["n_actions"] == 0' 'Cut disabled after left-padding click'
            cm_atspi click --name Paste --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            # Move non-blinking caret (reduce_motion) to end so it does not sit between MARK and center.
            cm_key End
            cm_wait_field_ocr 'Single-line text' padding-left-paste --present 'MARKcenter'

            # Right padding (4px right of TextInput inside TextField's 8px px_2 padding).
            cm_key ctrl+a
            sleep 0.1
            cm_move_click 3 $((fx + fw + 4)) $((fy + fh / 2))
            menu_info=$(cm_atspi find-menu --contains Paste)
            cm_assert_menu_item "$menu_info" Cut 'it["n_actions"] == 0' 'Cut disabled after right-padding click'
            cm_atspi click --name Paste --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            cm_wait_field_ocr 'Single-line text' padding-right-paste --present 'MARKcenterMARK'

            # 4. Text menu by keyboard at caret far along Single-line text.
            cm_key ctrl+a
            cm_key BackSpace
            cm_type '0123456789012345678901234567890123456789'
            sleep 0.15
            shot before-caret-single
            cm_key Shift+F10
            trace menu-open --field id=text-context-menu --field via=keyboard --minimum 2
            menu_info=$(cm_atspi find-menu --contains Paste)
            sleep 0.15
            shot after-caret-single
            spec_json=$(cm_build_placement_spec caret-right "$win_box" \
                "{\"field\":$(printf '%s' "$field_info" | "$python" -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["bounds"]))'),\"min_offset_x\":100}")
            cm_check placement "$case_dir/before-caret-single.png" "$case_dir/after-caret-single.png" "$spec_json"
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # 5. Multi-line text: keyboard at scrolled caret, then Cut, Undo, Select All, Copy, Paste.
            area_info=$(cm_atspi find --name 'Multi-line text')
            cm_atspi click --name 'Multi-line text' >/dev/null
            sleep 0.1
            local ln
            for ln in 1 2 3 4 5 6 7; do
                cm_type "row${ln}"
                cm_key Return
            done
            cm_type 'row8 scrolled caret end'
            sleep 0.15
            shot before-caret-multi
            cm_key Shift+F10
            trace menu-open --field id=text-context-menu --field via=keyboard --minimum 3
            menu_info=$(cm_atspi find-menu --contains Paste)
            sleep 0.15
            shot after-caret-multi
            spec_json=$(cm_build_placement_spec caret-multiline "$win_box" \
                "{\"field\":$(printf '%s' "$area_info" | "$python" -c 'import json,sys; print(json.dumps(json.load(sys.stdin)["bounds"]))')}")
            cm_check placement "$case_dir/before-caret-multi.png" "$case_dir/after-caret-multi.png" "$spec_json"
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # Multi-line text items: Cut, Undo, Select All, Copy, Paste on 2 short lines fitting in 3 visible rows.
            cm_key ctrl+a
            cm_key BackSpace
            cm_type 'delta'
            cm_key Return
            cm_type 'echo'
            sleep 0.15
            cm_key shift+Home
            sleep 0.1
            cm_key Shift+F10
            cm_atspi find-menu --contains Cut >/dev/null
            cm_atspi click --name Cut --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            cm_wait_field_ocr 'Multi-line text' multi-after-cut --present 'delta' --absent 'echo'

            cm_key Shift+F10
            cm_atspi find-menu --contains Undo >/dev/null
            cm_atspi click --name Undo --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            cm_wait_field_ocr 'Multi-line text' multi-after-undo --present 'delta' --present 'echo'

            cm_key Shift+F10
            cm_atspi find-menu --contains 'Select All' >/dev/null
            cm_atspi click --name 'Select All' --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            cm_key Shift+F10
            cm_atspi find-menu --contains Copy >/dev/null
            cm_atspi click --name Copy --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            cm_key Right
            cm_key space
            cm_key Shift+F10
            cm_atspi find-menu --contains Paste >/dev/null
            cm_atspi click --name Paste --role 'menu item' >/dev/null
            cm_atspi menu-absent >/dev/null
            cm_wait_field_ocr 'Multi-line text' multi-after-paste --present 'echo delta'

            # Verify no typed text leaked to any log.
            cm_check trace no-leaks "$case_dir/home" amberquartz copperstone MARK center 0123456789 scrolled delta echo
            cm_close_clean
            ;;

        cm-accessibility)
            cm_start 1
            trace context-menu-tour-init

            # Open menu from File actions via keyboard and inspect AT-SPI roles, states, and focus.
            cm_tab_to_target 'File actions' 'push button' >/dev/null
            cm_key Shift+F10
            menu_info=$(cm_atspi find-menu --contains Rename)
            printf 'Open menu AT-SPI: %s\n' "$menu_info"

            cm_assert_menu_item "$menu_info" Rename 'it["role"] == "menu item" and it["n_actions"] == 1 and it["focused"] is True' 'Rename is enabled, focused menu item'
            cm_assert_menu_item "$menu_info" Delete 'it["role"] == "menu item" and it["n_actions"] == 0' 'Delete is menu item with no click action'
            cm_assert_menu_item "$menu_info" Name 'it["role"] == "check menu item" and it["checkable"] is True and it["checked"] is True' 'Name is checked check menu item'
            cm_assert_menu_item "$menu_info" Date 'it["role"] == "check menu item" and it["checkable"] is True and it["checked"] is False' 'Date is unchecked check menu item'
            cm_assert_menu_item "$menu_info" Share 'it["role"] == "menu item" and it["n_actions"] == 1' 'Share is enabled menu item'

            # Check whether AT-SPI reports disabled state (not enabled or not sensitive) on Delete (known: YARD#27).
            del_atspi_disabled=no
            del_info=$(cm_atspi find --name Delete --role 'menu item')
            if "$python" -c 'import json,sys; d=json.loads(sys.argv[1]); raise SystemExit(0 if (not d["enabled"] or not d["sensitive"]) else 1)' "$del_info"; then
                del_atspi_disabled=yes
                printf 'Delete reported disabled state in AT-SPI: %s\n' "$del_info"
            else
                printf 'Known: YARD#27 — AT-SPI kept Enabled|Sensitive on disabled Delete menu item: %s; continuing to verify selection focus movement and Preview dialog.\n' "$del_info"
            fi

            # Moving selection moves AT-SPI focused state to Name.
            cm_key Down
            cm_atspi wait-focus --name Name --role 'check menu item' >/dev/null
            cm_key Escape
            cm_atspi menu-absent >/dev/null

            # Open Preview popover and verify Dialog role named Preview.
            cm_atspi click --name Preview --role 'push button' >/dev/null
            local dlg_info
            dlg_info=$(cm_atspi find --name Preview --role dialog)
            printf 'Preview popover AT-SPI dialog: %s\n' "$dlg_info"
            cm_key Escape
            cm_atspi absent --name Preview --role dialog >/dev/null

            cm_close_clean

            if [[ $del_atspi_disabled != yes ]]; then
                printf 'AT-SPI failed to clear Enabled|Sensitive on disabled menu item Delete (n_actions=0, menu/item/checkbox/focus/dialog checks all passed; known: YARD#27)\n' >&2
                return 1
            fi
            ;;

        *)
            printf 'Unknown context-menu case %s\n' "$case_name" >&2
            return 1
            ;;
    esac
}

prepare_case() {
    if [[ $case_name == cm-show-context-menu ]]; then
        block_case "$case_name" "AccessKit at YARD's pin (accesskit_atspi_common 0.19.1) does not forward Action::ShowContextMenu to AT-SPI; use Shift+F10 or the Menu key."
    else
        run_case "$case_name" cm_case
    fi
}
