# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

ui_atspi() {
    timeout 16s "$python" "$feature_root/ui-design-rules/linux-atspi.py" "$@" --pid "$app_pid"
}

ui_check() {
    "$python" "$feature_root/ui-design-rules/checks.py" "$@"
}

ui_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

ui_close_clean() {
    if [[ -z ${app_pid:-} ]]; then return 0; fi
    local wids wid
    wids=$(xdotool search --onlyvisible --pid "$app_pid" 2>/dev/null || true)
    for wid in $wids; do
        timeout 5s xdotool windowactivate --sync "$wid" || true
        timeout 5s xdotool key --clearmodifiers alt+F4 || true
        sleep 0.15
    done
    wait_until 15 ui_exited
    wait "$app_pid" || true
    app_pid=''
}

ui_json_field() {
    "$python" -c 'import json, sys; v = json.loads(sys.argv[1]);
for k in sys.argv[2].split("."):
    v = v[k]
print(v)' "$1" "$2"
}

ui_resize_window() {
    local w=$1 h=$2 x=${3:-100} y=${4:-60}
    timeout 5s xdotool windowmove --sync "$yard_window" "$x" "$y"
    timeout 5s xdotool windowsize --sync "$yard_window" "$w" "$h"
    local deadline=$((SECONDS + 5)) box bw bh
    while (( SECONDS < deadline )); do
        box=$(ui_atspi window-box --wid "$yard_window")
        bw=$(ui_json_field "$box" w)
        bh=$(ui_json_field "$box" h)
        if (( bw >= w - 40 && bw <= w + 40 && bh >= h - 40 && bh <= h + 40 )); then
            sleep 0.25
            return 0
        fi
        sleep 0.1
    done
    sleep 0.25
}

ui_park_pointer() {
    local box=$1 wx wy ww wh
    wx=$(ui_json_field "$box" x)
    wy=$(ui_json_field "$box" y)
    ww=$(ui_json_field "$box" w)
    wh=$(ui_json_field "$box" h)
    timeout 5s xdotool mousemove $((wx + ww - 20)) $((wy + wh - 20))
}

ui_capture_window() {
    local image=$1
    timeout 8s import -window "$yard_window" -depth 8 "$case_dir/$image.png"
}

ui_build_card_spec() {
    local tour_slug=$1 mode=$2 snap_json=$3 other_names_json=$4
    "$python" -c '
import json, sys
tour, mode = sys.argv[1], sys.argv[2]
snap = json.loads(sys.argv[3])
other_names = set(json.loads(sys.argv[4]))
other_boxes = [c for c in snap["controls"] if c["name"] in other_names]
win = snap["window"]
print(json.dumps({
    "tour": tour,
    "mode": mode,
    "origin": {"x": win["x"], "y": win["y"]},
    "window": win,
    "scale": 1.0,
    "title_bar_bottom": snap["title_bar_bottom"],
    "body_left": snap["body_left"],
    "headings": snap["headings"],
    "fields": snap["fields"],
    "controls": snap["controls"],
    "other_text_boxes": other_boxes,
}))
' "$tour_slug" "$mode" "$snap_json" "$other_names_json"
}

ui_build_narrow_spec() {
    local snap_json=$1
    "$python" -c '
import json, sys
snap = json.loads(sys.argv[1])
win = snap["window"]
print(json.dumps({
    "origin": {"x": win["x"], "y": win["y"]},
    "window": win,
    "scale": 1.0,
    "title_bar_bottom": snap["title_bar_bottom"],
    "body_left": snap["body_left"],
    "headings": snap["headings"],
    "controls": snap["controls"],
}))
' "$snap_json"
}

ui_run_tour() {
    local tour_var=$1 tour_slug=$2 init_span=$3 first_heading=$4 other_names_json=$5
    local home="$case_dir/home"
    local snap spec win_box

    unset CONTEXT_MENU_TOUR FORM_CONTROLS_TOUR APP_MENU_BAR_TOUR TEXT_AREA_TOUR
    ui_check write-settings "$home" '{"theme":{"mode":"dark"}}'
    export "$tour_var=1"
    start_app
    trace "$init_span"
    trace theme-apply --field mode=dark --message applied

    # 1. Wide window in One Dark.
    ui_resize_window 1000 820 100 60
    win_box=$(ui_atspi window-box --wid "$yard_window")
    ui_park_pointer "$win_box"
    sleep 0.25
    snap=$(ui_atspi snapshot --wid "$yard_window" --expect-heading "$first_heading")
    ui_capture_window "${tour_slug}-dark"
    spec=$(ui_build_card_spec "$tour_slug" dark "$snap" "$other_names_json")
    ui_check check-card "$case_dir/${tour_slug}-dark.png" "$spec"

    # 2. Switch to One Light via settings.json in the fresh YARD_HOME.
    ui_check write-settings "$home" '{"theme":{"mode":"light"}}'
    trace theme-apply --field mode=light --message applied
    sleep 0.3
    snap=$(ui_atspi snapshot --wid "$yard_window" --expect-heading "$first_heading")
    ui_capture_window "${tour_slug}-light"
    spec=$(ui_build_card_spec "$tour_slug" light "$snap" "$other_names_json")
    ui_check check-card "$case_dir/${tour_slug}-light.png" "$spec"

    # 3. Narrow 360px window: nothing passes the card's right edge.
    ui_resize_window 360 640 100 60
    win_box=$(ui_atspi window-box --wid "$yard_window")
    ui_park_pointer "$win_box"
    sleep 0.25
    snap=$(ui_atspi snapshot --wid "$yard_window" --expect-heading "$first_heading")
    ui_capture_window "${tour_slug}-narrow"
    spec=$(ui_build_narrow_spec "$snap")
    ui_check check-narrow "$case_dir/${tour_slug}-narrow.png" "$spec"

    ui_close_clean
    unset "$tour_var"
}

ui_dev_inspector() {
    local count
    unset FORM_CONTROLS_TOUR APP_MENU_BAR_TOUR TEXT_AREA_TOUR
    export CONTEXT_MENU_TOUR=1
    ui_check write-settings "$case_dir/home" '{"language":{"locale":"en"}}'
    start_app
    trace context-menu-tour-init
    card inspector-before 'Context menu' --phrase
    ui_check check-inspector "$case_dir" before
    for count in 1 2; do
        if ! timeout 5s xdotool windowactivate --sync "$yard_window" key --clearmodifiers ctrl+alt+i; then
            printf 'X11 could not send Ctrl+Alt+I to the YARD window.\n' >&2
            return 77
        fi
        trace inspector-toggle --message 'inspector toggled' --minimum "$count"
        if (( count == 1 )); then
            card inspector-open 'Element inspector' --phrase
            ui_check check-inspector "$case_dir" open
        else
            # The toggle is logged before the next frame is drawn.
            sleep 0.3
            card inspector-closed 'Context menu' --phrase
            ui_check check-inspector "$case_dir" closed
        fi
    done
    ui_close_clean
}

ui_case() {
    case "$case_name" in
        ui-context-menu)
            ui_run_tour CONTEXT_MENU_TOUR context-menu context-menu-tour-init 'File actions' \
                '["File actions","Actions","Preview"]'
            ;;
        ui-form-controls)
            ui_run_tour FORM_CONTROLS_TOUR form-controls form-controls-tour-init 'Choices' \
                '["Wrap lines","Toggle required error","Light","Dark"]'
            ;;
        ui-app-menu-bar)
            ui_run_tour APP_MENU_BAR_TOUR app-menu-bar app-menu-bar-tour-init 'Edit and language fixtures' \
                '["Switch to Vietnamese"]'
            ;;
        ui-spot-check)
            ui_run_tour TEXT_AREA_TOUR text-area text-area-tour-init 'Notes' \
                '["Clear"]'
            ;;
        ui-dev-inspector)
            ui_dev_inspector
            ;;
        *)
            printf 'Unknown ui-design-rules case %s\n' "$case_name" >&2
            return 1
            ;;
    esac
}

prepare_case() {
    run_case "$case_name" ui_case
}
