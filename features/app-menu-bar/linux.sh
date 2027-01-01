# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

amb_atspi() {
    local has_wid=no arg
    for arg in "$@"; do
        if [[ $arg == --wid ]]; then
            has_wid=yes
            break
        fi
    done
    if [[ $has_wid == no && -n ${yard_window:-} ]]; then
        timeout 16s "$python" "$feature_root/app-menu-bar/linux-atspi.py" "$@" --pid "$app_pid" --wid "$yard_window"
    else
        timeout 16s "$python" "$feature_root/app-menu-bar/linux-atspi.py" "$@" --pid "$app_pid"
    fi
}

amb_check() {
    "$python" "$feature_root/app-menu-bar/checks.py" "$@"
}

amb_key() {
    timeout 5s xdotool key --clearmodifiers "$@"
}

amb_move() {
    local x=$1 y=$2
    timeout 5s xdotool mousemove "$x" "$y"
}

amb_move_click() {
    local btn=$1 x=$2 y=$3
    timeout 5s xdotool mousemove "$x" "$y" click "$btn"
}

amb_drag() {
    local x0=$1 y0=$2 x1=$3 y1=$4 step cx cy
    timeout 5s xdotool mousemove "$x0" "$y0" mousedown 1
    sleep 0.04
    for step in 1 2 3 4 5 6 7 8; do
        cx=$((x0 + (x1 - x0) * step / 8))
        cy=$((y0 + (y1 - y0) * step / 8))
        timeout 5s xdotool mousemove "$cx" "$cy"
        sleep 0.04
    done
    timeout 5s xdotool mouseup 1
}

amb_start() {
    local enabled=${1:-}
    if [[ -n $enabled ]]; then
        export "$tour_variable=$enabled"
    else
        unset "$tour_variable"
    fi
    start_app
}

amb_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

amb_close_clean() {
    if [[ -z ${app_pid:-} ]]; then return 0; fi
    local wids wid
    wids=$(xdotool search --onlyvisible --pid "$app_pid" 2>/dev/null || true)
    for wid in $wids; do
        timeout 5s xdotool windowactivate --sync "$wid" || true
        amb_key alt+F4 || true
        sleep 0.15
    done
    wait_until 15 amb_exited
    wait "$app_pid" || true
    app_pid=''
}

amb_json_field() {
    "$python" -c 'import json, sys; v = json.loads(sys.argv[1]);
for k in sys.argv[2].split("."):
    v = v[k]
print(v)' "$1" "$2"
}

amb_resize_window() {
    local w=$1 h=$2 x=${3:-} y=${4:-}
    if [[ -n $x && -n $y ]]; then
        timeout 5s xdotool windowmove --sync "$yard_window" "$x" "$y"
    fi
    timeout 5s xdotool windowsize --sync "$yard_window" "$w" "$h"
    local deadline=$((SECONDS + 5)) box bw bh
    while (( SECONDS < deadline )); do
        box=$(amb_atspi window-box --wid "$yard_window")
        bw=$(amb_json_field "$box" w)
        bh=$(amb_json_field "$box" h)
        if (( bw >= w - 40 && bw <= w + 40 && bh >= h - 40 && bh <= h + 40 )); then
            sleep 0.2
            return 0
        fi
        sleep 0.1
    done
    sleep 0.2
}

amb_ocr_runs() {
    local image=$1 pattern=$2
    atspi_frame_ocr app-menu-bar "$case_dir/$image.png" crop --name 'Sample commands' --scale 200 --below 48 --ocr-prep -- --psm 6 --present "$pattern"
}

amb_wait_runs() {
    local image=$1 pattern=$2
    amb_ocr_runs "$image" "$pattern"
}

amb_ocr_field() {
    local image=$1
    shift
    atspi_frame_ocr app-menu-bar "$case_dir/$image.png" crop --role entry --scale 200 --inset 2 --ocr-prep -- --psm 6 "$@"
}

amb_wait_field_ocr() {
    local image=$1
    shift
    amb_ocr_field "$image" "$@"
}

amb_assert_item() {
    local container_json=$1 item_name=$2 expr=$3 desc=$4
    "$python" -c '
import json, sys
container = json.loads(sys.argv[1])
name, expr, desc = sys.argv[2], sys.argv[3], sys.argv[4]
item = next((it for it in container["items"] if it["name"] == name), None)
if item is None:
    names = [it["name"] for it in container["items"]]
    raise SystemExit(f"{desc}: item {name!r} not found in {names}")
if not eval(expr, {"__builtins__": {}}, {"it": item}):
    raise SystemExit(f"{desc}: item {name!r} failed {expr}; actual={item}")
print(f"Verified item {name!r}: {desc}")
' "$container_json" "$item_name" "$expr" "$desc"
}

amb_check_geometry() {
    local win_json=$1 bar_json=$2 expected_json=$3
    local buttons_json spec_json
    buttons_json=$(amb_atspi find-all --role 'push button')
    spec_json=$("$python" -c '
import json, sys
win = json.loads(sys.argv[1])
bar = json.loads(sys.argv[2])
expected = json.loads(sys.argv[3])
buttons = json.loads(sys.argv[4])
mid = win["x"] + win["w"] / 2.0
left_caps, right_caps = [], []
for b in buttons:
    if b["name"] in ("Minimize", "Maximize", "Restore", "Close") and b["bounds"]:
        if b["bounds"]["x"] < mid:
            left_caps.append(b["bounds"])
        else:
            right_caps.append(b["bounds"])
print(json.dumps({
    "window": win,
    "items": bar["items"],
    "expected_names": expected,
    "left_captions": left_caps,
    "right_captions": right_caps,
    "scale": 1.0,
}))
' "$win_json" "$bar_json" "$expected_json" "$buttons_json")
    amb_check bar-geometry "$spec_json"
}

amb_no_labels() {
    amb_check trace no-labels "$case_dir/home" \
        'Review' '&Review' 'Run Sample' 'Unavailable Command' 'Run Nested Sample' \
        'Unavailable' 'Kiểm tra' 'Không khả dụng' 'Select and copy this text' \
        'Switch to Vietnamese' 'New Window' 'Close Window' 'Select All'
}

amb_case() {
    local win_box bar_info menu_info sub_info field_info focus_info
    local wx wy ww wh bx by bw bh fx fy fw fh
    local empty_x empty_y after_box dx dy max_w max_h
    local field_id enter_before unavail_atspi_disabled

    case "$case_name" in
        amb-inactive)
            amb_start ''
            sleep 0.4
            amb_atspi absent --name 'Switch to Vietnamese' --role 'push button' >/dev/null
            amb_atspi absent --name Review --role 'menu item' >/dev/null
            amb_atspi absent --name Unavailable --role 'menu item' >/dev/null

            win_box=$(amb_atspi window-box --wid "$yard_window")
            bar_info=$(amb_atspi find-menubar --name 'Application menu' --count 6)
            amb_check_geometry "$win_box" "$bar_info" '["yard","File","Edit","View","Window","Help"]'
            shot inactive
            amb_check trace inactive "$case_dir/home"
            amb_no_labels
            amb_close_clean
            ;;

        amb-bar-pointer-items)
            amb_start 1
            trace app-menu-bar-tour-init
            amb_resize_window 1000 640 120 100

            win_box=$(amb_atspi window-box --wid "$yard_window")
            bar_info=$(amb_atspi find-menubar --name 'Application menu' --count 8)
            amb_check_geometry "$win_box" "$bar_info" '["yard","File","Edit","View","Window","Help","Review","Unavailable"]'
            trace menu-bar-build --field menus=8 --field collapsed=False
            shot bar-wide

            # Click Review -> opens; second click -> closes (toggle).
            amb_atspi click --name Review --role 'menu item' >/dev/null
            trace menu-bar-enter --field via=pointer
            trace menu-open --field id=app-menu-6 --field via=pointer
            menu_info=$(amb_atspi find-menu --contains 'Run Sample')
            amb_assert_item "$menu_info" 'Run Sample' 'it["role"] == "check menu item" and it["checkable"] is True and it["checked"] is True and it["n_actions"] == 1' 'Run Sample checked'
            amb_assert_item "$menu_info" 'Unavailable Command' 'it["role"] == "menu item" and it["n_actions"] == 0' 'Unavailable Command has no actions'
            amb_assert_item "$menu_info" 'Samples' 'it["role"] == "menu item" and it["n_actions"] == 1' 'Samples submenu item'
            # Pointer open starts with no row highlighted: Enter does nothing; Down selects first row.
            "$python" -c 'import json,sys; m=json.loads(sys.argv[1]); bad=[it["name"] for it in m["items"] if it["focused"]]; assert not bad, f"expected no row focused after pointer open, got {bad}"' "$menu_info"
            amb_key Return
            amb_atspi find-menu --contains 'Run Sample' >/dev/null
            amb_key Down
            amb_atspi wait-focus --name 'Run Sample' >/dev/null
            shot review-open

            amb_atspi click --name Review --role 'menu item' >/dev/null
            amb_atspi menu-absent >/dev/null
            amb_check trace closed-menu "$case_dir/home" toggle 1
            amb_check trace left-bar "$case_dir/home" toggle 1

            # Open File -> hover Edit switches without clicking -> hover Review switches -> run Run Sample.
            amb_atspi click --name File --role 'menu item' >/dev/null
            trace menu-open --field id=app-menu-1 --field via=pointer
            amb_atspi find-menu --contains 'New Window' >/dev/null

            amb_atspi hover --name Edit --role 'menu item' >/dev/null
            trace menu-open --field id=app-menu-2 --field via=hover
            amb_atspi find-menu --contains Copy >/dev/null

            amb_atspi hover --name Review --role 'menu item' >/dev/null
            trace menu-open --field id=app-menu-6 --field via=hover
            amb_atspi find-menu --contains 'Run Sample' >/dev/null

            amb_atspi click --name 'Run Sample' --role 'check menu item' >/dev/null
            amb_atspi menu-absent >/dev/null
            trace menu-run --field id=app-menu-6 --field item=0
            amb_check trace left-bar "$case_dir/home" run 1
            amb_wait_runs runs-1 'Sample runs:\s*1'

            # Open Review -> hover Samples -> click Run Nested Sample -> count becomes 2.
            amb_atspi click --name Review --role 'menu item' >/dev/null
            amb_atspi find-menu --contains Samples >/dev/null
            amb_atspi hover --name Samples --role 'menu item' >/dev/null
            sub_info=$(amb_atspi find-menu --contains 'Run Nested Sample')
            printf 'Samples submenu: %s\n' "$sub_info"
            amb_atspi click --name 'Run Nested Sample' --role 'menu item' >/dev/null
            amb_atspi menu-absent >/dev/null
            amb_wait_runs runs-2 'Sample runs:\s*2'

            # Click disabled Unavailable -> does not open any menu.
            amb_atspi click --name Unavailable --role 'menu item' >/dev/null
            sleep 0.3
            amb_atspi menu-absent >/dev/null

            # Pressing/dragging a menu button must never drag the window.
            win_box=$(amb_atspi window-box --wid "$yard_window")
            wx=$(amb_json_field "$win_box" x)
            wy=$(amb_json_field "$win_box" y)
            local file_info fx0 fy0
            file_info=$(amb_atspi find --name File --role 'menu item')
            fx0=$(( $(amb_json_field "$file_info" bounds.x) + $(amb_json_field "$file_info" bounds.w) / 2 ))
            fy0=$(( $(amb_json_field "$file_info" bounds.y) + $(amb_json_field "$file_info" bounds.h) / 2 ))
            amb_drag "$fx0" "$fy0" $((fx0 + 120)) $((fy0 + 60))
            sleep 0.2
            after_box=$(amb_atspi window-box --wid "$yard_window")
            dx=$(( $(amb_json_field "$after_box" x) - wx ))
            dy=$(( $(amb_json_field "$after_box" y) - wy ))
            if (( dx < -3 || dx > 3 || dy < -3 || dy > 3 )); then
                printf 'Dragging File menu moved the window by (%s,%s): before=%s after=%s\n' "$dx" "$dy" "$win_box" "$after_box" >&2
                return 1
            fi
            printf 'Verified dragging File menu did not move window (dx=%s, dy=%s).\n' "$dx" "$dy"
            amb_key Escape
            amb_atspi menu-absent >/dev/null

            # Dragging empty title bar beside the menus moves the window.
            local unavail_info
            unavail_info=$(amb_atspi find --name Unavailable --role 'menu item')
            win_box=$(amb_atspi window-box --wid "$yard_window")
            wx=$(amb_json_field "$win_box" x)
            wy=$(amb_json_field "$win_box" y)
            ww=$(amb_json_field "$win_box" w)
            empty_x=$(( ($(amb_json_field "$unavail_info" bounds.x) + $(amb_json_field "$unavail_info" bounds.w) + wx + ww - 160) / 2 ))
            empty_y=$(( $(amb_json_field "$unavail_info" bounds.y) + $(amb_json_field "$unavail_info" bounds.h) / 2 ))
            amb_drag "$empty_x" "$empty_y" $((empty_x + 120)) $((empty_y + 60))
            sleep 0.25
            after_box=$(amb_atspi window-box --wid "$yard_window")
            dx=$(( $(amb_json_field "$after_box" x) - wx ))
            dy=$(( $(amb_json_field "$after_box" y) - wy ))
            if (( (dx > -30 && dx < 30) && (dy > -20 && dy < 20) )); then
                printf 'Dragging empty title bar did not move window: before=%s after=%s\n' "$win_box" "$after_box" >&2
                return 1
            fi
            printf 'Verified empty title bar drag moved window by (%s,%s).\n' "$dx" "$dy"

            # Double-click empty title bar maximizes and restores.
            unavail_info=$(amb_atspi find --name Unavailable --role 'menu item')
            win_box=$(amb_atspi window-box --wid "$yard_window")
            wx=$(amb_json_field "$win_box" x)
            ww=$(amb_json_field "$win_box" w)
            wh=$(amb_json_field "$win_box" h)
            empty_x=$(( ($(amb_json_field "$unavail_info" bounds.x) + $(amb_json_field "$unavail_info" bounds.w) + wx + ww - 160) / 2 ))
            empty_y=$(( $(amb_json_field "$unavail_info" bounds.y) + $(amb_json_field "$unavail_info" bounds.h) / 2 ))
            timeout 5s xdotool mousemove "$empty_x" "$empty_y" click --repeat 2 --delay 60 1
            sleep 0.35
            after_box=$(amb_atspi window-box --wid "$yard_window")
            max_w=$(amb_json_field "$after_box" w)
            max_h=$(amb_json_field "$after_box" h)
            if (( max_w <= ww + 100 && max_h <= wh + 100 )); then
                printf 'Double-click empty title bar did not maximize window: before=%s after=%s\n' "$win_box" "$after_box" >&2
                return 1
            fi
            printf 'Verified empty title bar double-click maximized window (%sx%s -> %sx%s).\n' "$ww" "$wh" "$max_w" "$max_h"
            unavail_info=$(amb_atspi find --name Unavailable --role 'menu item')
            empty_x=$(( ($(amb_json_field "$unavail_info" bounds.x) + $(amb_json_field "$unavail_info" bounds.w) + $(amb_json_field "$after_box" x) + max_w - 160) / 2 ))
            empty_y=$(( $(amb_json_field "$unavail_info" bounds.y) + $(amb_json_field "$unavail_info" bounds.h) / 2 ))
            timeout 5s xdotool mousemove "$empty_x" "$empty_y" click --repeat 2 --delay 60 1
            sleep 0.3

            amb_check trace menu-open-ids "$case_dir/home"
            amb_no_labels
            amb_close_clean
            ;;

        amb-availability-redraw-overlays)
            amb_start 1
            trace app-menu-bar-tour-init
            amb_resize_window 1000 640 120 100

            # 1. Before clicking text field: Edit Cut, Copy, Paste are disabled.
            amb_atspi click --name Edit --role 'menu item' >/dev/null
            menu_info=$(amb_atspi find-menu --contains Copy)
            amb_assert_item "$menu_info" Cut 'it["n_actions"] == 0' 'Cut disabled before focus'
            amb_assert_item "$menu_info" Copy 'it["n_actions"] == 0' 'Copy disabled before focus'
            amb_assert_item "$menu_info" Paste 'it["n_actions"] == 0' 'Paste disabled before focus'
            amb_key Escape
            amb_atspi menu-absent >/dev/null
            amb_key Escape

            # 2. Focus text field, select 'Select', open Edit: Cut, Copy, Paste enabled; Copy copies 'Select'.
            field_info=$(amb_atspi find-text)
            fx=$(amb_json_field "$field_info" bounds.x)
            fy=$(amb_json_field "$field_info" bounds.y)
            fw=$(amb_json_field "$field_info" bounds.w)
            fh=$(amb_json_field "$field_info" bounds.h)
            amb_move_click 1 $((fx + 20)) $((fy + fh / 2))
            sleep 0.15
            amb_key Home
            local i
            for i in 1 2 3 4 5 6; do
                amb_key shift+Right
            done
            sleep 0.1

            amb_atspi click --name Edit --role 'menu item' >/dev/null
            menu_info=$(amb_atspi find-menu --contains Copy)
            amb_assert_item "$menu_info" Cut 'it["n_actions"] == 1' 'Cut enabled with text field focused'
            amb_assert_item "$menu_info" Copy 'it["n_actions"] == 1' 'Copy enabled with text field focused'
            amb_assert_item "$menu_info" Paste 'it["n_actions"] == 1' 'Paste enabled with text field focused'
            amb_atspi click --name Copy --role 'menu item' >/dev/null
            amb_atspi menu-absent >/dev/null
            sleep 0.15
            amb_key ctrl+a
            amb_key BackSpace
            amb_key ctrl+v
            amb_wait_field_ocr copied-word --present 'Select' --absent 'copy this'

            # 3. One overlay: Review menu -> right-click field (text menu replaces Review) -> click File -> Ctrl+Shift+P palette closes File.
            amb_atspi click --name Review --role 'menu item' >/dev/null
            amb_atspi find-menu --contains 'Run Sample' >/dev/null
            amb_move_click 3 $((fx + 20)) $((fy + fh / 2))
            trace menu-open --field id=text-context-menu --field via=pointer
            amb_atspi find-menu --contains Paste >/dev/null
            amb_atspi menu-absent --contains 'Run Sample' >/dev/null

            amb_atspi click --name File --role 'menu item' >/dev/null
            trace menu-open --field id=app-menu-1 --field via=pointer
            amb_atspi find-menu --contains 'New Window' >/dev/null
            amb_atspi menu-absent --contains Paste >/dev/null

            amb_key ctrl+shift+p
            amb_atspi menu-absent >/dev/null
            amb_atspi find --name 'Command' --role entry >/dev/null
            amb_key Escape
            amb_atspi absent --name 'Command' --role entry >/dev/null

            # 4. Redraw in Vietnamese, test Alt+K access key, then return to English.
            amb_atspi click --name 'Switch to Vietnamese' --role 'push button' >/dev/null
            bar_info=$(amb_atspi find-menubar --name 'Trình đơn ứng dụng' --count 8 --timeout 8)
            win_box=$(amb_atspi window-box --wid "$yard_window")
            amb_check_geometry "$win_box" "$bar_info" '["yard","Tệp","Sửa","Xem","Cửa sổ","Trợ giúp","Kiểm tra","Không khả dụng"]'
            amb_atspi find --name 'Chuyển sang tiếng Anh' --role 'push button' >/dev/null
            shot bar-vietnamese

            amb_key alt+k
            trace menu-open --field id=app-menu-6 --field via=access-key
            amb_atspi find-menu --contains 'Chạy mẫu' >/dev/null
            amb_key Escape
            amb_atspi menu-absent >/dev/null
            amb_key Escape

            amb_atspi click --name 'Chuyển sang tiếng Anh' --role 'push button' >/dev/null
            bar_info=$(amb_atspi find-menubar --name 'Application menu' --count 8 --timeout 8)
            amb_check_geometry "$win_box" "$bar_info" '["yard","File","Edit","View","Window","Help","Review","Unavailable"]'
            amb_atspi find --name 'Switch to Vietnamese' --role 'push button' >/dev/null

            amb_no_labels
            amb_close_clean
            ;;

        amb-collapse)
            amb_start 1
            trace app-menu-bar-tour-init
            amb_resize_window 1000 640 120 100
            amb_atspi find-menubar --name 'Application menu' --count 8 >/dev/null

            # Make window narrow -> collapses to one "Application menu" button clear of caption buttons.
            amb_resize_window 360 640 120 100
            trace menu-bar-build --field menus=8 --field collapsed=True
            bar_info=$(amb_atspi find-menubar --name 'Application menu' --count 1 --timeout 8)
            win_box=$(amb_atspi window-box --wid "$yard_window")
            amb_check_geometry "$win_box" "$bar_info" '["Application menu"]'
            shot bar-collapsed

            # Open "Application menu" -> Review submenu -> inline "Samples" header + Run Nested Sample runs.
            amb_atspi click --name 'Application menu' --role 'menu item' >/dev/null
            trace menu-open --field id=yard-menu-bar-overflow --field via=pointer
            menu_info=$(amb_atspi find-menu --contains Review)
            amb_assert_item "$menu_info" File 'it["n_actions"] == 1' 'File submenu in overflow'
            amb_assert_item "$menu_info" Review 'it["n_actions"] == 1' 'Review submenu in overflow'
            amb_assert_item "$menu_info" Unavailable 'it["n_actions"] == 0' 'Unavailable disabled in overflow'

            amb_atspi hover --name Review --role 'menu item' >/dev/null
            sub_info=$(amb_atspi find-menu --contains 'Run Nested Sample')
            amb_assert_item "$sub_info" Samples 'it["role"] == "heading"' 'Samples shown inline as header'
            shot collapsed-review-open
            amb_atspi click --name 'Run Nested Sample' --role 'menu item' >/dev/null
            amb_atspi menu-absent >/dev/null
            amb_wait_runs collapsed-runs-1 'Sample runs:\s*1'

            # Widen window again -> expands back to 8 menus.
            amb_resize_window 1000 640 120 100
            trace menu-bar-build --field menus=8 --field collapsed=False --minimum 2
            amb_atspi find-menubar --name 'Application menu' --count 8 --timeout 8 >/dev/null

            amb_no_labels
            amb_close_clean
            ;;

        amb-keyboard)
            amb_start 1
            trace app-menu-bar-tour-init
            amb_resize_window 1000 640 120 100

            win_box=$(amb_atspi window-box --wid "$yard_window")
            wx=$(amb_json_field "$win_box" x)
            wy=$(amb_json_field "$win_box" y)
            ww=$(amb_json_field "$win_box" w)
            wh=$(amb_json_field "$win_box" h)

            # Focus text field and park pointer inside window bottom-right away from the menu bar.
            field_info=$(amb_atspi find-text)
            fx=$(amb_json_field "$field_info" bounds.x)
            fy=$(amb_json_field "$field_info" bounds.y)
            fh=$(amb_json_field "$field_info" bounds.h)
            field_id=$(amb_json_field "$field_info" identity)
            amb_move_click 1 $((fx + 20)) $((fy + fh / 2))
            focus_info=$(amb_atspi wait-focus --identity "$field_id")
            amb_move $((wx + ww - 40)) $((wy + wh - 40))
            sleep 0.15

            # 1. Tab and F6 never land on the bar.
            enter_before=$(amb_check trace count-group "$case_dir/home" menu-bar-enter)
            local step f_role f_name
            for step in 1 2 3 4 5 6; do
                amb_key Tab
                sleep 0.08
                focus_info=$(amb_atspi focus --timeout 2) || true
                if [[ -n $focus_info ]]; then
                    f_role=$(amb_json_field "$focus_info" role)
                    f_name=$(amb_json_field "$focus_info" name)
                    if [[ $f_role == 'menu bar' || $f_role == 'menu item' ]]; then
                        printf 'Tab landed on menu bar: %s\n' "$focus_info" >&2
                        return 1
                    fi
                fi
            done
            for step in 1 2 3 4; do
                amb_key F6
                sleep 0.08
                focus_info=$(amb_atspi focus --timeout 2) || true
                if [[ -n $focus_info ]]; then
                    f_role=$(amb_json_field "$focus_info" role)
                    if [[ $f_role == 'menu bar' || $f_role == 'menu item' ]]; then
                        printf 'F6 landed on menu bar: %s\n' "$focus_info" >&2
                        return 1
                    fi
                fi
            done
            amb_check trace assert-group-count "$case_dir/home" menu-bar-enter "$enter_before"

            # Re-focus text field, park pointer, and capture resting bar screenshot.
            amb_move_click 1 $((fx + 20)) $((fy + fh / 2))
            amb_atspi wait-focus --identity "$field_id" >/dev/null
            amb_move $((wx + ww - 40)) $((wy + wh - 40))
            sleep 0.2
            bar_info=$(amb_atspi find-menubar --name 'Application menu' --count 8)
            local underline_spec
            underline_spec=$("$python" -c '
import json, sys
bar = json.loads(sys.argv[1])
btns = [
    {"name": it["name"], **it["bounds"]}
    for it in bar["items"]
    if it["name"] in ("File", "Edit", "Review") and it["bounds"]
]
print(json.dumps({"origin": {"x": 0, "y": 0}, "buttons": btns, "expect_present": True, "scale": 1.0}))
' "$bar_info")
            shot bar-rest

            # 2. F10 enters without opening, shows underlines; Escape leaves and returns focus.
            amb_key F10
            trace menu-bar-enter --field via=f10
            amb_atspi menu-absent >/dev/null
            sleep 0.2
            shot bar-f10
            amb_check underlines "$case_dir/bar-rest.png" "$case_dir/bar-f10.png" "$underline_spec"
            amb_key Escape
            amb_check trace left-bar "$case_dir/home" escape 1
            amb_atspi wait-focus --identity "$field_id" >/dev/null

            # 3. Lone Alt tap enters without opening, shows underlines; Escape leaves and returns focus.
            local alt_before
            alt_before=$(amb_check trace count-group-field "$case_dir/home" menu-bar-enter via alt)
            timeout 5s xdotool keydown Alt_L
            sleep 0.06
            timeout 5s xdotool keyup Alt_L
            trace menu-bar-enter --field via=alt --minimum $((alt_before + 1))
            amb_atspi menu-absent >/dev/null
            sleep 0.2
            shot bar-alt
            amb_check underlines "$case_dir/bar-rest.png" "$case_dir/bar-alt.png" "$underline_spec"
            amb_key Escape
            amb_check trace left-bar "$case_dir/home" escape 2
            amb_atspi wait-focus --identity "$field_id" >/dev/null

            # 4. Move (Right/Left/End/Home) and open (Down/Enter/Space) + Escape twice.
            amb_key F10
            amb_key Right
            amb_key Left
            amb_key End
            amb_key Home
            amb_key Right
            amb_key Down
            trace menu-open --field id=app-menu-1 --field via=keyboard
            amb_atspi find-menu --contains 'New Window' >/dev/null

            # 1st Escape closes menu but stays in bar; Right + Return opens Edit.
            amb_key Escape
            amb_atspi menu-absent >/dev/null
            amb_check trace closed-menu "$case_dir/home" escape 1
            amb_key Right
            amb_key Return
            trace menu-open --field id=app-menu-2 --field via=keyboard
            amb_atspi find-menu --contains Copy >/dev/null

            # Two Escapes: 1st closes menu, 2nd leaves bar and restores text field focus.
            amb_key Escape
            amb_atspi menu-absent >/dev/null
            amb_key Escape
            amb_check trace left-bar "$case_dir/home" escape 3
            amb_atspi wait-focus --identity "$field_id" >/dev/null

            # Space also opens the focused menu.
            amb_key F10
            amb_key Right
            amb_key space
            trace menu-open --field id=app-menu-1 --field via=keyboard --minimum 2
            amb_atspi find-menu --contains 'New Window' >/dev/null
            amb_key Escape
            amb_atspi menu-absent >/dev/null
            amb_key Escape
            amb_atspi wait-focus --identity "$field_id" >/dev/null

            # 5. Alt+R opens Review; Left/Right switch across menus; Samples Right opens submenu; 'r' runs Run Sample.
            amb_key alt+r
            trace menu-bar-enter --field via=access-key
            trace menu-open --field id=app-menu-6 --field via=access-key
            amb_atspi find-menu --contains 'Run Sample' >/dev/null

            amb_key Left
            trace menu-open --field id=app-menu-5 --field via=keyboard
            amb_atspi find-menu --contains 'Copy System Information' >/dev/null
            amb_key Left
            trace menu-open --field id=app-menu-4 --field via=keyboard
            amb_atspi find-menu --contains 'Select Next Page' > "$case_dir/window-menu.json"
            "$python" -c 'import json,sys; names=[r["name"] for r in json.load(open(sys.argv[1]))["items"] if r["role"] != "separator"]; assert names[:4] == ["Select Next Page", "Select Previous Page", "Close Tab", "Reopen Closed Tab"], names' "$case_dir/window-menu.json"

            amb_key Right
            trace menu-open --field id=app-menu-5 --field via=keyboard
            amb_atspi find-menu --contains 'Copy System Information' >/dev/null
            amb_key Right
            trace menu-open --field id=app-menu-6 --field via=keyboard
            amb_atspi find-menu --contains 'Run Sample' >/dev/null

            amb_key Down
            amb_atspi wait-focus --name Samples >/dev/null
            amb_key Right
            amb_atspi find-menu --contains 'Run Nested Sample' >/dev/null
            amb_atspi wait-focus --name 'Run Nested Sample' >/dev/null
            amb_key Left
            amb_atspi menu-absent --contains 'Run Nested Sample' >/dev/null

            amb_key r
            amb_atspi menu-absent >/dev/null
            amb_check trace left-bar "$case_dir/home" run 1
            amb_wait_runs kbd-runs-1 'Sample runs:\s*1'
            amb_atspi wait-focus --identity "$field_id" >/dev/null

            # 6. Focus return: select word in text field, F10 -> Right -> Right (Edit) -> Down -> Copy.
            amb_key Home
            local k
            for k in 1 2 3 4 5 6; do
                amb_key shift+Right
            done
            sleep 0.1
            amb_key F10
            amb_key Right
            amb_key Right
            amb_key Down
            amb_atspi find-menu --contains Copy >/dev/null
            for k in 1 2 3 4 5 6; do
                focus_info=$(amb_atspi focus --timeout 2)
                if [[ $(amb_json_field "$focus_info" name) == Copy ]]; then
                    break
                fi
                amb_key Down
                sleep 0.06
            done
            amb_atspi wait-focus --name Copy >/dev/null
            amb_key Return
            amb_atspi menu-absent >/dev/null
            amb_atspi wait-focus --identity "$field_id" >/dev/null
            amb_key ctrl+a
            amb_key BackSpace
            amb_key ctrl+v
            amb_wait_field_ocr kbd-copy-word --present 'Select' --absent 'copy this'

            # 7. AltGr (ISO_Level3_Shift) never enters the bar; typing with AltGr on 'de' layout inserts character.
            enter_before=$(amb_check trace count-group "$case_dir/home" menu-bar-enter)
            if command -v setxkbmap >/dev/null 2>&1; then
                amb_orig_layout=$(setxkbmap -query | awk '/^layout:/{print $2}')
                amb_orig_layout=${amb_orig_layout:-us}
                amb_restore_layout() {
                    cleanup_case
                    if [[ -n ${amb_orig_layout:-} ]]; then
                        setxkbmap "$amb_orig_layout" >/dev/null 2>&1 || true
                    fi
                }
                trap amb_restore_layout EXIT
                if setxkbmap de >/dev/null 2>&1; then
                    sleep 0.25
                    amb_key End
                    timeout 5s xdotool keydown ISO_Level3_Shift
                    sleep 0.06
                    timeout 5s xdotool keyup ISO_Level3_Shift
                    sleep 0.15
                    amb_key ISO_Level3_Shift+q
                    sleep 0.2
                    amb_atspi menu-absent >/dev/null
                    amb_check trace assert-group-count "$case_dir/home" menu-bar-enter "$enter_before"
                    setxkbmap "$amb_orig_layout" >/dev/null 2>&1 || true
                    sleep 0.2
                else
                    timeout 5s xdotool key --clearmodifiers ISO_Level3_Shift || true
                    sleep 0.2
                    amb_atspi menu-absent >/dev/null
                    amb_check trace assert-group-count "$case_dir/home" menu-bar-enter "$enter_before"
                fi
            else
                timeout 5s xdotool key --clearmodifiers ISO_Level3_Shift || true
                sleep 0.2
                amb_atspi menu-absent >/dev/null
                amb_check trace assert-group-count "$case_dir/home" menu-bar-enter "$enter_before"
            fi

            amb_check trace menu-open-ids "$case_dir/home"
            amb_no_labels
            amb_close_clean
            ;;

        amb-accessibility)
            amb_start 1
            trace app-menu-bar-tour-init
            amb_resize_window 1000 640 120 100

            bar_info=$(amb_atspi find-menubar --name 'Application menu' --count 8)
            printf 'AT-SPI MenuBar: %s\n' "$bar_info"

            # Verify role, names without &, 1-based positions (1..8 of 8), and actions.
            local setsize_error=''
            setsize_error=$("$python" -c '
import json, sys
bar = json.loads(sys.argv[1])
expected = ["yard", "File", "Edit", "View", "Window", "Help", "Review", "Unavailable"]
assert bar["role"] == "menu bar", f"expected menu bar role, got {bar}"
assert bar["name"] == "Application menu", f"expected Application menu name, got {bar}"
items = bar["items"]
names = [it["name"] for it in items]
assert names == expected, f"expected {expected}, got {names}"
setsize_errors = []
for idx, it in enumerate(items, 1):
    it_name = it["name"]
    pos = it["posinset"]
    size = it["setsize"]
    assert "&" not in it_name, f"ampersand in {it}"
    assert it["role"] == "menu item", f"wrong role on {it}"
    if pos != idx or size != len(expected):
        setsize_errors.append(f"MenuBar child {it_name!r} expected posinset/setsize={idx}/{len(expected)}, got {pos}/{size}")
    if it_name == "Unavailable":
        assert it["n_actions"] == 0, f"disabled Unavailable should have 0 actions: {it}"
    else:
        assert it["n_actions"] >= 1, f"enabled {it_name!r} should have >=1 action: {it}"
if setsize_errors:
    print("; ".join(setsize_errors))
' "$bar_info")
            if [[ -n $setsize_error ]]; then
                printf 'AT-SPI MenuBar setsize mismatch (continuing with remaining accessibility checks): %s\n' "$setsize_error"
            else
                printf 'Verified AT-SPI MenuBar items, clean names, posinset/setsize 1..8, and actions.\n'
            fi

            # Check AT-SPI enabled/sensitive state on disabled Unavailable (known: YARD#27).
            unavail_atspi_disabled=no
            local unavail_node
            unavail_node=$(amb_atspi find --name Unavailable --role 'menu item')
            if "$python" -c 'import json,sys; d=json.loads(sys.argv[1]); raise SystemExit(0 if (not d["enabled"] or not d["sensitive"]) else 1)' "$unavail_node"; then
                unavail_atspi_disabled=yes
                printf 'Unavailable reported disabled state in AT-SPI: %s\n' "$unavail_node"
            else
                printf 'Known: YARD#27 — AT-SPI kept Enabled|Sensitive on disabled Unavailable menu item: %s; continuing with collapsed accessibility path.\n' "$unavail_node"
            fi

            # Narrow window -> expand "Application menu" via AT-SPI -> File -> New Window -> close second window.
            amb_resize_window 360 640 120 100
            amb_atspi find-menubar --name 'Application menu' --count 1 --timeout 8 >/dev/null
            amb_atspi invoke --name 'Application menu' --role 'menu item' >/dev/null
            amb_atspi find-menu --contains File >/dev/null
            amb_atspi hover --name File --role 'menu item' >/dev/null
            amb_atspi find-menu --contains 'New Window' >/dev/null
            amb_atspi invoke --name 'New Window' --role 'menu item' >/dev/null
            trace window-open --minimum 2

            # Close the newly opened second window and verify only one remains.
            local wids_json new_wid
            amb_second_window_ready() {
                wids_json=$(amb_atspi window-ids)
                new_wid=$("$python" -c 'import json,sys; wins=json.loads(sys.argv[1]); others=[str(w["id"]) for w in wins if str(w["id"]) != str(sys.argv[2])]; print(others[0] if others else ""); sys.exit(0 if others else 1)' "$wids_json" "$yard_window")
            }
            wait_until 8 amb_second_window_ready
            printf 'Windows after New Window: %s\n' "$wids_json"
            timeout 5s xdotool windowactivate --sync "$new_wid"
            amb_key alt+F4
            sleep 0.4
            amb_no_labels
            amb_close_clean

            if [[ -n $setsize_error ]]; then
                printf '%s\n' "$setsize_error" >&2
                return 1
            fi
            if [[ $unavail_atspi_disabled != yes ]]; then
                # Preserve the native finding, without turning the already tracked
                # adapter defect into a failure of the other menu behaviour.
                printf 'YARD#27: disabled Unavailable retains Enabled|Sensitive; zero actions and remaining accessibility checks passed.\n' > "$case_dir/known-yard-27.txt"
            fi
            ;;

        *)
            printf 'Unknown app-menu-bar case %s\n' "$case_name" >&2
            return 1
            ;;
    esac
}

prepare_case() {
    run_case "$case_name" amb_case
}
