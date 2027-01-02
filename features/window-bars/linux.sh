# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

wb_atspi() {
    timeout 16s "$python" "$feature_root/window-bars/linux-atspi.py" "$@" --pid "$app_pid"
}

wb_check() {
    "$python" "$feature_root/window-bars/checks.py" "$@"
}

wb_key() {
    timeout 5s xdotool key --clearmodifiers "$@"
}

wb_drag() {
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

wb_start() {
    local mode=${1:-}
    if [[ -n $mode ]]; then
        export "$tour_variable=$mode"
    else
        unset "$tour_variable"
    fi
    start_app
}

wb_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

wb_close_clean() {
    timeout 5s xdotool windowactivate --sync "$yard_window"
    wb_key alt+F4
    wait_until 15 wb_exited
    wait "$app_pid" || true
    app_pid=''
}

wb_json_field() {
    "$python" -c 'import json, sys; v = json.loads(sys.argv[1]);
for k in sys.argv[2].split("."):
    v = v[k]
print(v)' "$1" "$2"
}

wb_popup_ocr_once() {
    # Usage: wb_popup_ocr_once <image> <win_box_json> <item_box_json> <find|absent> <label>
    local image=$1 win_json=$2 item_json=$3 mode=$4 label=$5
    local wx wy iy ih ox oy rw rh
    wx=$(wb_json_field "$win_json" x)
    wy=$(wb_json_field "$win_json" y)
    iy=$(wb_json_field "$item_json" bounds.y)
    ih=$(wb_json_field "$item_json" bounds.h)
    ox=$wx
    (( ox < 0 )) && ox=0
    oy=$(( iy - 260 ))
    (( oy < wy )) && oy=$wy
    (( oy < 0 )) && oy=0
    rw=380
    rh=$(( iy + ih - oy ))
    timeout 8s import -window root -crop "${rw}x${rh}+${ox}+${oy}" +repage -resize 200% -depth 8 "$case_dir/$image.png" &&
        wb_check popup-ocr tesseract "$case_dir/$image.png" "$ox" "$oy" 2 "$mode" "$label"
}

wb_wait_popup_ocr() {
    local image=$1 win_json=$2 item_json=$3 mode=$4 label=$5
    local deadline=$((SECONDS + 6)) out=''
    while (( SECONDS < deadline )); do
        if out=$(wb_popup_ocr_once "$image" "$win_json" "$item_json" "$mode" "$label" 2>/dev/null); then
            printf '%s\n' "$out"
            return 0
        fi
        sleep 0.15
    done
    # One final run with stderr visible for diagnostic logging.
    wb_popup_ocr_once "$image" "$win_json" "$item_json" "$mode" "$label"
}

wb_click_popup_row() {
    local image=$1 win_json=$2 item_json=$3 label=$4
    local box cx cy
    box=$(wb_wait_popup_ocr "$image" "$win_json" "$item_json" find "$label")
    cx=$(( $(wb_json_field "$box" x) + $(wb_json_field "$box" w) / 2 ))
    cy=$(( $(wb_json_field "$box" y) + $(wb_json_field "$box" h) / 2 ))
    timeout 5s xdotool mousemove "$cx" "$cy" click 1
}

wb_case() {
    local info left_box right_box tb_box sb_box mid_box win_box item_box row_box
    local initial_w resized_w reset_w sash_x sash_y snap_x item_id tick1 tick2
    local mid_x toggle_x spec_json

    case "$case_name" in
        wb-off)
            wb_start ''
            sleep 0.4
            # S47: yard dev mounts the Tours side bar and its Activity Bar/left toggle;
            # verify none of window_bars_tour's own bars, toggles, views, or items register.
            wb_atspi absent --name 'Status Bar' >/dev/null
            wb_atspi absent --name 'Toggle Right Side Bar' >/dev/null
            wb_atspi absent --name 'Toggle Search' >/dev/null
            wb_atspi absent --name Search --role 'push button,toggle button' >/dev/null
            wb_atspi absent --name Tasks --role 'push button,toggle button' >/dev/null
            wb_atspi absent --name Workspace --role 'push button' >/dev/null
            shot off
            wb_check trace off "$case_dir/home"
            ;;

        wb-plain-sidebars)
            wb_start plain
            trace window-bars-tour-register

            # At start: Activity Bar with Search/Tasks, both side bars closed, toggles visible.
            wb_atspi find --name 'Activity Bar' >/dev/null
            wb_atspi find --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            wb_atspi find --name 'Toggle Right Side Bar' --role 'push button,toggle button' >/dev/null
            wb_atspi find --name Search --role 'push button,toggle button' >/dev/null
            info=$(wb_atspi find --name Tasks --role 'push button,toggle button')
            printf 'Tasks activity icon: %s\n' "$info"
            wb_atspi absent --name Search --not-role 'push button,toggle button' >/dev/null
            wb_atspi absent --name Explorer --role 'push button,toggle button' >/dev/null
            wb_atspi absent --name Outline --role 'push button,toggle button' >/dev/null
            shot plain-start

            # Left toggle opens left side bar on Search (side-bar-show #1).
            wb_atspi click --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=left --field view=search --field open=True
            left_box=$(wb_atspi find --name Search --not-role 'push button,toggle button')
            printf 'Left side bar Search opened: %s\n' "$left_box"

            # Right toggle opens right side bar on Explorer (#2) and shows view icons in title bar.
            wb_atspi click --name 'Toggle Right Side Bar' --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=right --field view=explorer --field open=True
            wb_atspi find --name Explorer --not-role 'push button,toggle button' >/dev/null
            wb_atspi find --name Explorer --role 'push button,toggle button' >/dev/null
            wb_atspi find --name Outline --role 'push button,toggle button' >/dev/null

            # Switch right side bar to Outline (#3), then close via right toggle (#4).
            wb_atspi click --name Outline --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=right --field view=outline --field open=True
            wb_atspi find --name Outline --not-role 'push button,toggle button' >/dev/null
            wb_atspi click --name 'Toggle Right Side Bar' --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=right --field open=False
            wb_atspi absent --name Outline --role 'push button,toggle button' >/dev/null
            wb_atspi absent --name Explorer --role 'push button,toggle button' >/dev/null

            # Activity Bar icons: switch to Tasks (#5), close on shown view (#6), reopen on Tasks (#7).
            wb_atspi click --name Tasks --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=left --field view=tasks --field open=True
            wb_atspi find --name Tasks --not-role 'push button,toggle button' >/dev/null
            wb_atspi click --name Tasks --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=left --field open=False
            wb_atspi absent --name Tasks --not-role 'push button,toggle button' >/dev/null
            wb_atspi click --name Tasks --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=left --field view=tasks --field open=True --minimum 2
            wb_atspi find --name Tasks --not-role 'push button,toggle button' >/dev/null

            # Keyboard toggles: Ctrl+B closes (#8) and reopens (#9) left; Ctrl+Alt+B opens (#10) and closes (#11) right.
            wb_key ctrl+b
            trace side-bar-show --field side_bar=left --field open=False --minimum 2
            wb_key ctrl+b
            trace side-bar-show --field side_bar=left --field open=True --minimum 4
            wb_key ctrl+alt+b
            trace side-bar-show --field side_bar=right --field open=True --minimum 3
            wb_key ctrl+alt+b
            trace side-bar-show --field side_bar=right --field open=False --minimum 2

            # Sash resize, double-click reset, and snap-close below 10rem.
            left_box=$(wb_atspi find --name Tasks --not-role 'push button,toggle button')
            initial_w=$(wb_json_field "$left_box" bounds.w)
            sash_x=$(( $(wb_json_field "$left_box" bounds.x) + initial_w ))
            sash_y=$(( $(wb_json_field "$left_box" bounds.y) + $(wb_json_field "$left_box" bounds.h) / 2 ))
            wb_drag "$sash_x" "$sash_y" $((sash_x + 70)) "$sash_y"
            sleep 0.25
            left_box=$(wb_atspi find --name Tasks --not-role 'push button,toggle button')
            resized_w=$(wb_json_field "$left_box" bounds.w)
            printf 'Sash drag width: initial=%s resized=%s\n' "$initial_w" "$resized_w"
            (( resized_w >= initial_w + 35 )) || {
                printf 'Expected sash drag to widen left side bar: initial=%s resized=%s\n' "$initial_w" "$resized_w" >&2
                return 1
            }
            # Double-click sash to reset to 16rem (near initial_w).
            sash_x=$(( $(wb_json_field "$left_box" bounds.x) + resized_w ))
            timeout 5s xdotool mousemove "$sash_x" "$sash_y" click --repeat 2 --delay 60 1
            sleep 0.25
            left_box=$(wb_atspi find --name Tasks --not-role 'push button,toggle button')
            reset_w=$(wb_json_field "$left_box" bounds.w)
            printf 'Sash double-click reset width: %s (initial=%s)\n' "$reset_w" "$initial_w"
            (( reset_w >= initial_w - 8 && reset_w <= initial_w + 8 )) || {
                printf 'Expected sash double-click to reset near %s, got %s\n' "$initial_w" "$reset_w" >&2
                return 1
            }
            # Resizing and resetting must not log any side-bar-show group (still 11).
            wb_check trace count-side-bar-show "$case_dir/home" 11

            # Drag sash below 10rem to snap-close (#12).
            sash_x=$(( $(wb_json_field "$left_box" bounds.x) + reset_w ))
            snap_x=$(( $(wb_json_field "$left_box" bounds.x) + 40 ))
            wb_drag "$sash_x" "$sash_y" "$snap_x" "$sash_y"
            trace side-bar-show --field side_bar=left --field open=False --minimum 3
            wb_atspi absent --name Tasks --not-role 'push button,toggle button' >/dev/null
            shot plain-after-sash
            ;;

        wb-joined)
            wb_start joined
            trace window-bars-tour-register
            wb_atspi click --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=left --field open=True
            wb_atspi click --name 'Toggle Right Side Bar' --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=right --field open=True
            sleep 0.3

            tb_box=$(wb_atspi find --name 'Title Bar')
            sb_box=$(wb_atspi find --name 'Status Bar')
            left_box=$(wb_atspi find --name Search --not-role 'push button,toggle button')
            right_box=$(wb_atspi find --name Explorer --not-role 'push button,toggle button')
            wb_atspi absent --name Pages --role 'page tab list' >/dev/null
            mid_box=$(wb_atspi find --name 'Title Bar · Middle')
            shot joined-open
            spec_json=$("$python" -c '
import json, sys
print(json.dumps({
    "origin": {"x": 0, "y": 0},
    "title_bar": json.loads(sys.argv[1])["bounds"],
    "title_middle_item": json.loads(sys.argv[5])["bounds"],
    "status_bar": json.loads(sys.argv[2])["bounds"],
    "left_side_bar": json.loads(sys.argv[3])["bounds"],
    "right_side_bar": json.loads(sys.argv[4])["bounds"],
}))' "$tb_box" "$sb_box" "$left_box" "$right_box" "$mid_box")
            wb_check joined "$case_dir/joined-open.png" open "$spec_json"

            # Close left side bar: title bar left returns to title_bar middle color.
            local sample_left_x
            sample_left_x=$(( $(wb_json_field "$left_box" bounds.x) + 12 ))
            wb_atspi click --name 'Toggle Left Side Bar' --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=left --field open=False
            sleep 0.3
            wb_atspi absent --name Pages --role 'page tab list' >/dev/null
            mid_box=$(wb_atspi find --name 'Title Bar · Middle')
            right_box=$(wb_atspi find --name Explorer --not-role 'push button,toggle button')
            shot joined-left-closed
            spec_json=$("$python" -c '
import json, sys
print(json.dumps({
    "origin": {"x": 0, "y": 0},
    "title_bar": json.loads(sys.argv[1])["bounds"],
    "title_middle_item": json.loads(sys.argv[5])["bounds"],
    "right_side_bar": json.loads(sys.argv[4])["bounds"],
    "status_bar": json.loads(sys.argv[2])["bounds"],
    "sample_left_x": int(sys.argv[3]),
}))' "$tb_box" "$sb_box" "$sample_left_x" "$right_box" "$mid_box")
            wb_check joined "$case_dir/joined-left-closed.png" closed-left "$spec_json"
            ;;

        wb-items-and-popups)
            wb_start plain
            trace window-bars-tour-register

            # Verify bar items and ticking status bar item.
            wb_atspi find --name 'Toggle Search' >/dev/null
            wb_atspi find --name 'Title Bar · Middle' >/dev/null
            wb_atspi find --name 'Focus Search' >/dev/null
            item_box=$(wb_atspi find --name 'Status Bar · Left')
            wb_atspi find --name 'Status Bar · Middle, a text that is too long for its place' >/dev/null
            trace window-bars-tour-update --field seconds=1 --timeout 8
            tick1=$(wb_atspi find --prefix 'Status Bar · Right · ' --timeout 6)
            trace window-bars-tour-update --field seconds=2 --timeout 8
            tick2=$(wb_atspi find --prefix 'Status Bar · Right · ' --timeout 6)
            printf 'Ticking item observed: %s -> %s\n' "$(wb_json_field "$tick1" name)" "$(wb_json_field "$tick2" name)"

            # Click Status Bar · Left to open Recent Files popup; verify placement.
            # Check rendered row text and placement via cropped OCR.
            win_box=$(wb_atspi window-bounds)
            printf 'Window bounds: %s\n' "$win_box"
            item_box=$(wb_atspi click --name 'Status Bar · Left')
            item_id=$(wb_json_field "$item_box" identity)
            trace item-popup --field extension=window_bars_tour --field id=tour-status-left --field open=True --message opened
            row_box=$(wb_wait_popup_ocr popup-open-main "$win_box" "$item_box" find 'main.rs')
            wb_wait_popup_ocr popup-open-shell "$win_box" "$item_box" find 'shell.rs' >/dev/null
            shot popup-open
            spec_json=$("$python" -c '
import json, sys
print(json.dumps({
    "item": json.loads(sys.argv[1])["bounds"],
    "popup_row": json.loads(sys.argv[2]),
    "window": json.loads(sys.argv[3]),
}))' "$item_box" "$row_box" "$win_box")
            wb_check popup-geometry "$spec_json"

            # Escape closes popup and returns focus to Status Bar · Left.
            wb_key Escape
            trace item-popup --field id=tour-status-left --field open=False --message closed --event-field reason=escape
            wb_wait_popup_ocr popup-after-escape "$win_box" "$item_box" absent 'main.rs'
            wb_atspi wait-focus --identity "$item_id" >/dev/null

            # Keyboard activation (Enter) reopens popup; F6 closes popup and moves region focus.
            wb_key Return
            trace item-popup --field id=tour-status-left --field open=True --message opened --minimum 2
            # The first row's keyboard focus ring interferes with OCR; use the next row for pixels.
            wb_wait_popup_ocr popup-reopen-enter "$win_box" "$item_box" find 'shell.rs' >/dev/null
            # Rows are exposed as named list items: keyboard opening must focus the first one.
            wb_atspi wait-focus --name 'main.rs' --role 'list item' >"$case_dir/popup-reopen-enter-focus.json"
            wb_key F6
            trace item-popup --field id=tour-status-left --field open=False --message closed --minimum 2
            trace window-focus-region --message 'region focused'
            wb_wait_popup_ocr popup-after-f6 "$win_box" "$item_box" absent 'main.rs'

            # Reopen and click a row (shell.rs): chooses row, closes popup, returns focus to item.
            wb_atspi click --name 'Status Bar · Left' >/dev/null
            trace item-popup --field id=tour-status-left --field open=True --message opened --minimum 3
            wb_click_popup_row popup-click-shell "$win_box" "$item_box" 'shell.rs'
            trace window-bars-tour-choose --field row=shell.rs --message chosen
            trace item-popup --field id=tour-status-left --field open=False --message closed --event-field 'reason=dismissed by its view'
            wb_wait_popup_ocr popup-after-row "$win_box" "$item_box" absent 'main.rs'
            wb_atspi wait-focus --identity "$item_id" >/dev/null

            # Reopen and click body outside popup: closes with reason='click outside'.
            wb_atspi click --name 'Status Bar · Left' >/dev/null
            trace item-popup --field id=tour-status-left --field open=True --message opened --minimum 4
            wb_wait_popup_ocr popup-before-outside "$win_box" "$item_box" find 'main.rs' >/dev/null
            local win_x win_y win_w win_h body_x body_y
            win_x=$(wb_json_field "$win_box" x)
            win_y=$(wb_json_field "$win_box" y)
            win_w=$(wb_json_field "$win_box" w)
            win_h=$(wb_json_field "$win_box" h)
            if (( win_w <= 0 || win_h <= 0 )); then
                printf 'Invalid window bounds for outside click: %s\n' "$win_box" >&2
                return 1
            fi
            body_x=$(( win_x + win_w / 2 ))
            body_y=$(( win_y + win_h / 2 ))
            timeout 5s xdotool mousemove -- "$body_x" "$body_y"
            timeout 5s xdotool click 1
            trace item-popup --field id=tour-status-left --field open=False --message closed --event-field 'reason=click outside'
            wb_wait_popup_ocr popup-after-outside "$win_box" "$item_box" absent 'main.rs'

            # Reopen and click item again: toggles popup closed (reason='item clicked').
            wb_atspi click --name 'Status Bar · Left' >/dev/null
            trace item-popup --field id=tour-status-left --field open=True --message opened --minimum 5
            wb_wait_popup_ocr popup-before-toggle "$win_box" "$item_box" find 'main.rs' >/dev/null
            wb_atspi click --name 'Status Bar · Left' >/dev/null
            trace item-popup --field id=tour-status-left --field open=False --message closed --event-field 'reason=item clicked'
            wb_wait_popup_ocr popup-after-toggle "$win_box" "$item_box" absent 'main.rs'

            # Reopen and open Command Palette modal: modal closes popup (reason='modal opened').
            wb_atspi click --name 'Status Bar · Left' >/dev/null
            trace item-popup --field id=tour-status-left --field open=True --message opened --minimum 6
            wb_wait_popup_ocr popup-before-modal "$win_box" "$item_box" find 'main.rs' >/dev/null
            wb_key ctrl+shift+p
            trace item-popup --field id=tour-status-left --field open=False --message closed --event-field 'reason=modal opened'
            wb_wait_popup_ocr popup-after-modal "$win_box" "$item_box" absent 'main.rs'
            wb_key Escape
            ;;

        wb-page-and-remembered)
            wb_start plain
            trace window-bars-tour-register

            # Click Workspace item (+) in Activity Bar.
            wb_atspi click --name Workspace --role 'push button' >/dev/null
            trace item-click --field extension=window_bars_tour --field id=tour-activity --message dispatching
            trace page-open --field page=workspace --message opened
            trace page-bars --field page=workspace --field status_bar=tabs

            wb_atspi find --name 'a.rs' >/dev/null
            wb_atspi find --name 'b.rs' >/dev/null
            wb_atspi find --name 'c.rs' >/dev/null
            wb_atspi find --name 'Close Workspace' --role 'push button' >/dev/null
            # The page claims status-bar tabs; the title bar keeps page tabs.
            wb_atspi find --name Workspace --role 'page tab' >/dev/null
            # A status claim moves the center item to the left group.
            info=$(wb_atspi find --name 'Status Bar · Middle, a text that is too long for its place')
            mid_x=$(wb_json_field "$info" bounds.x)
            info=$(wb_atspi find --name 'a.rs' --role 'page tab')
            (( mid_x < $(wb_json_field "$info" bounds.x) )) || {
                printf 'Status Bar · Middle did not move before the claimed tabs\n' >&2
                return 1
            }
            shot page-open

            # Select b.rs tab.
            wb_atspi click --name 'b.rs' >/dev/null
            trace window-bars-tour-select --field tab=b.rs --message selected
            wb_atspi find --name 'Tab: b.rs' >/dev/null

            # Hover c.rs and close it.
            wb_atspi hover --name 'c.rs' >/dev/null
            sleep 0.15
            wb_atspi click --name 'Close c.rs' >/dev/null
            trace window-bars-tour-close-tab --field tab=c.rs --message closed
            wb_atspi absent --name 'c.rs' >/dev/null

            # Shift+Escape (ToggleZoom) is refused under an open page.
            wb_key shift+Escape
            sleep 0.25
            wb_check trace zoom-refused "$case_dir/home"

            # Open both side bars, quit cleanly, verify session.json, and restart with same YARD_HOME.
            wb_key ctrl+b
            trace side-bar-show --field side_bar=left --field open=True
            wb_key ctrl+alt+b
            trace side-bar-show --field side_bar=right --field open=True
            sleep 0.2
            wb_close_clean
            wb_check trace session "$case_dir/home"

            # Variables suppress restored pages in S45; side bars still restore.
            wb_start plain
            wb_atspi absent --name 'Close Workspace' --role 'push button' >/dev/null
            wb_atspi click --name Workspace --role 'push button' >/dev/null
            wb_atspi find --name 'Close Workspace' --role 'push button' >/dev/null
            wb_atspi find --name Search --not-role 'push button,toggle button' >/dev/null
            wb_atspi find --name Explorer --not-role 'push button,toggle button' >/dev/null
            shot page-remembered

            # Close Workspace and verify bar middles return and Pages strip disappears.
            wb_atspi click --name 'Close Workspace' --role 'push button' >/dev/null
            trace page-close --field page=workspace --message closed
            wb_atspi absent --name 'Close Workspace' --role 'push button' >/dev/null
            wb_atspi absent --name 'a.rs' >/dev/null
            wb_atspi absent --name Pages --role 'page tab list' >/dev/null
            wb_atspi find --name 'Title Bar · Middle' >/dev/null
            wb_atspi find --name 'Status Bar · Middle, a text that is too long for its place' >/dev/null
            shot page-closed
            ;;

        wb-show-a-view)
            wb_start plain
            trace window-bars-tour-register

            # Toggle Search opens left side bar on Search.
            wb_atspi click --name 'Toggle Search' >/dev/null
            trace view-show --field extension=window_bars_tour --field id=search --field by=toggle
            wb_atspi find --name Search --role 'entry,text' >/dev/null

            # Clicking Toggle Search again closes left side bar.
            wb_atspi click --name 'Toggle Search' >/dev/null
            trace view-show --field extension=window_bars_tour --field id=search --field by=toggle --minimum 2
            wb_atspi absent --name Search --role 'entry,text' >/dev/null

            # With Tasks shown, Toggle Search switches to Search.
            wb_atspi click --name Tasks --role 'push button,toggle button' >/dev/null
            trace side-bar-show --field side_bar=left --field view=tasks --field open=True
            wb_atspi find --name Tasks --not-role 'push button,toggle button' >/dev/null
            wb_atspi click --name 'Toggle Search' >/dev/null
            trace view-show --field extension=window_bars_tour --field id=search --field by=toggle --minimum 3
            wb_atspi find --name Search --role 'entry,text' >/dev/null
            wb_atspi absent --name Tasks --not-role 'push button,toggle button' >/dev/null

            # Close left side bar, then Focus Search opens it and focuses its field.
            wb_key ctrl+b
            trace side-bar-show --field side_bar=left --field open=False
            wb_atspi absent --name Search --role 'entry,text' >/dev/null
            wb_atspi click --name 'Focus Search' >/dev/null
            trace view-show --field extension=window_bars_tour --field id=search --field by=focus
            wb_atspi wait-focus --name Search --role 'entry,text' >/dev/null
            timeout 8s xdotool type --delay 30 --clearmodifiers 'yard-search-check'
            wb_atspi wait-text --name Search --role 'entry,text' --value 'yard-search-check' >/dev/null
            shot show-view-focused

            # Quit with Search open, verify session.json, and restart with same YARD_HOME.
            wb_close_clean
            wb_check trace search-session "$case_dir/home"
            wb_start plain
            trace window-bars-tour-register
            wb_atspi find --name Search --role 'entry,text' >/dev/null
            shot show-view-restored
            ;;
        wb-inactive-title-bar)
            wb_check write-settings "$case_dir/home" '{"theme":{"mode":"dark","dark":"Dark Modern"}}'
            wb_start plain
            trace window-bars-tour-register
            trace theme-apply --field mode=dark --message applied
            local first=$yard_window second='' gtk_json
            timeout 5s xdotool windowactivate --sync "$first"
            timeout 5s xdotool windowsize --sync "$first" 800 520
            timeout 5s xdotool windowmove --sync "$first" 40 40
            sleep 0.4
            timeout 8s import -window "$first" "$case_dir/titlebar-active.png"
            tb_box=$(wb_atspi find --name 'Toggle Left Side Bar' --role 'push button,toggle button')
            mid_box=$(wb_atspi find --name 'Title Bar · Middle')
            gtk_json=$("$python" "$feature_root/window-options/x11.py" observe "$first")
            local spec_json
            spec_json=$("$python" -c '
import json, sys
obs = json.loads(sys.argv[1])
x, y, _, _ = obs["x_window"]
gtk = obs["gtk_extents"] or [0, 0, 0, 0]
tog = json.loads(sys.argv[2])["bounds"]
mid = json.loads(sys.argv[3])["bounds"]
left = tog["x"] + tog["w"] + 12 - x
right = mid["x"] - 12 - x
if right - left < 16:
    raise SystemExit(f"No empty title bar gap between toggle ({tog}) and middle ({mid})")
top = max(gtk[2] + 6, tog["y"] - y + 4)
height = max(8, min(14, tog["h"] - 8))
print(json.dumps({
    "sample_rect": {"x": left, "y": top, "w": right - left, "h": height},
    "expected_active": [24, 24, 24],
    "expected_inactive": [31, 31, 31],
}))' "$gtk_json" "$tb_box" "$mid_box")
            timeout 5s xdotool key --clearmodifiers ctrl+shift+n
            wb_second_window() {
                second=$(xdotool search --onlyvisible --pid "$app_pid" | awk -v first="$first" '$1 != first {print; exit}')
                [[ -n $second ]]
            }
            wait_until 10 wb_second_window
            timeout 5s xdotool windowmove --sync "$second" 900 120
            timeout 5s xdotool windowsize --sync "$second" 600 400
            timeout 5s xdotool windowactivate --sync "$second"
            [[ $(xdotool getactivewindow) -eq $second ]]
            sleep 0.35
            timeout 8s import -window "$first" "$case_dir/titlebar-inactive.png"
            wb_check inactive-title-bar "$case_dir/titlebar-active.png" "$case_dir/titlebar-inactive.png" "$spec_json"
            timeout 5s xdotool windowactivate --sync "$second" key --clearmodifiers ctrl+q
            wait_until 15 wb_exited
            wait "$app_pid" || true
            app_pid=''
            return 0
            ;;
        *)
            printf 'Unknown window-bars case %s\n' "$case_name" >&2
            return 1
            ;;
    esac
    wb_close_clean
}

prepare_case() {
    run_case "$case_name" wb_case
}
