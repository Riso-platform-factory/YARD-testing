# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

fc_checks() {
    "$python" "$feature_root/$slug/checks.py" "$@"
}

fc_resize_window() {
    timeout 5s xdotool windowmove "$yard_window" 40 20 || true
    timeout 5s xdotool windowsize --sync "$yard_window" 1100 1000 || true
    timeout 5s xdotool windowactivate --sync "$yard_window" || true
    sleep 0.2
}

fc_shot_1x() {
    timeout 8s import -window "$yard_window" -depth 8 "$case_dir/$1.png"
}

fc_park_pointer() {
    local boxes_json=$1 px py
    read -r px py < <("$python" -c 'import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
w = d["window"]
print(w["x"] + max(40, w["w"] - 40), w["y"] + min(80, max(40, w["h"] // 8)))' "$boxes_json")
    timeout 5s xdotool mousemove --sync "$((px - 2))" "$py" mousemove --sync "$px" "$py"
    sleep 0.15
}

fc_verify_visuals() {
    local palette=$1
    local boxes_json="$case_dir/card-boxes.json"
    local row_json="$case_dir/resting-row.json"
    local row_top row_bottom hover_sx hover_sy rest_rect band_top band_bottom file_sx file_sy file_rect

    fc_checks atspi-card-boxes --pid "$app_pid" --wid "$yard_window" > "$boxes_json"
    fc_park_pointer "$boxes_json"

    # 1. Hover "Resting row" and verify its background stays Window (not Highlight),
    # then move the pointer away before checking the rest of the card.
    fc_shot_1x card
    read -r row_top row_bottom < <("$python" -c 'import json, sys
b = json.load(open(sys.argv[1], encoding="utf-8"))["boxes"]
f, s = b["Filled"], b["Switch"]
print(f[1] + f[3], s[1])' "$boxes_json")
    fc_checks find-resting-row "$case_dir/card.png" "$palette" \
        --top "$row_top" --bottom "$row_bottom" --scale 1.0 > "$row_json"
    read -r hover_sx hover_sy rest_rect < <("$python" -c 'import json, sys
w = json.load(open(sys.argv[1], encoding="utf-8"))["window"]
rr = json.load(open(sys.argv[2], encoding="utf-8"))
hx, hy = rr["hover_point"]
print(w["x"] + hx, w["y"] + hy, ",".join(str(v) for v in rr["resting_rect"]))' "$boxes_json" "$row_json")
    timeout 5s xdotool mousemove --sync "$((hover_sx - 2))" "$hover_sy" mousemove --sync "$hover_sx" "$hover_sy"
    sleep 0.2
    fc_shot_1x hover-resting
    fc_checks check-resting-row "$case_dir/hover-resting.png" "$palette" --rect "$rest_rect" --scale 1.0
    fc_park_pointer "$boxes_json"

    # 2. Verify all 8 swatches, swatch labels, headings, status, checkbox label, and footer.
    fc_shot_1x card
    read -r band_top band_bottom < <("$python" -c 'import json, sys
b = json.load(open(sys.argv[1], encoding="utf-8"))["boxes"]
t, s = b["Windows forced colors"], b["Active system palette"]
print(t[1] + t[3], s[1])' "$boxes_json")
    fc_checks check-swatches "$case_dir/card.png" "$palette" \
        --scale 1.0 --band-top "$band_top" --band-bottom "$band_bottom"
    fc_checks check-card-text "$case_dir/card.png" "$palette" --boxes "$boxes_json" --scale 1.0

    # 3. Open and close the File menu, then verify "File" glyphs stay WindowText on Window.
    read -r file_sx file_sy file_rect < <("$python" -c 'import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
w = d["window"]
fx, fy, fw, fh = d["boxes"]["File"]
print(w["x"] + fx + fw // 2, w["y"] + fy + fh // 2, f"{fx},{fy},{fw},{fh}")' "$boxes_json")
    timeout 5s xdotool mousemove --sync "$((file_sx - 2))" "$file_sy" mousemove --sync "$file_sx" "$file_sy" click 1
    fc_checks atspi-wait-menu --pid "$app_pid" --state open
    timeout 5s xdotool key --clearmodifiers Escape
    fc_checks atspi-wait-menu --pid "$app_pid" --state closed
    fc_park_pointer "$boxes_json"
    sleep 0.1
    fc_shot_1x file-after-close
    fc_checks check-text "$case_dir/file-after-close.png" "$palette" \
        --label File --rect "$file_rect" --inset 4 --fg WindowText --bg Window
}

fc_case_run() {
    local tour_case=${case_name#forced-colors-}
    local home="$case_dir/home"
    local after=0

    fc_checks write-settings "$home" '{"theme":{"mode":"dark"},"accessibility":{"high_contrast":"system"}}'
    export "$tour_variable=$tour_case"
    start_app
    fc_resize_window

    trace windows-forced-colors-tour-init --field "case=$tour_case"
    "$python" "$feature_root/app-menu-bar/linux-atspi.py" click --pid "$app_pid" --wid "$yard_window" --name "$tour_case" --role "page tab"
    if [[ $tour_case == unavailable ]]; then
        trace a11y-apply --field forced_colors=False --field high_contrast=True
        trace color-snapshot --field forced_colors=False
        card initial "Windows forced colors"
        a11y name "Windows forced colors" --pid "$app_pid"
        a11y name "No active palette" --pid "$app_pid"
    else
        trace a11y-apply --field forced_colors=True
        trace color-snapshot --field forced_colors=True
        card initial "Windows forced colors"
        a11y name "Windows forced colors" --pid "$app_pid"
        a11y name "Active system palette" --pid "$app_pid"
    fi

    case "$tour_case" in
        aquatic|desert|dusk|night-sky|custom)
            fc_verify_visuals "$tour_case"
            ;;
    esac

    if [[ $tour_case == transition ]]; then
        after=$(wc -l < "$home/logs/lifecycle.jsonl")
        click Second
        fc_checks wait-step-end "$home" --case transition --step second --after "$after"
        shot step-second

        after=$(wc -l < "$home/logs/lifecycle.jsonl")
        click Duplicate
        fc_checks wait-step-end "$home" --case transition --step duplicate --after "$after"
        shot step-duplicate

        after=$(wc -l < "$home/logs/lifecycle.jsonl")
        click Off
        fc_checks wait-step-end "$home" --case transition --step off --after "$after"
        a11y name "No active palette" --pid "$app_pid"
        shot step-off

        after=$(wc -l < "$home/logs/lifecycle.jsonl")
        click First
        fc_checks wait-step-end "$home" --case transition --step first --after "$after"
        a11y name "Active system palette" --pid "$app_pid"
        shot step-first
    fi

    shot final
    # Stop the app cleanly so full shutdown logs are flushed before verification.
    stop_process "$app_pid"
    app_pid=''
    fc_checks logs "$tour_case" "$home" --os linux
}

prepare_case() { run_case "$case_name" fc_case_run; }
