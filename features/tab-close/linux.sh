# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

tc_atspi() {
    timeout 20s "$python" "$feature_root/tab-close/linux-atspi.py" "$@" --pid "$app_pid"
}

tc_check() {
    "$python" "$feature_root/tab-close/checks.py" "$@"
}

tc_key() {
    timeout 5s xdotool key --clearmodifiers "$@"
}

tc_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

tc_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window" || true
    tc_key alt+F4 || true
    wait_until 15 tc_exited
    wait "$app_pid" || true
    app_pid=''
}

tc_seed() {
    "$python" "$feature_root/i18n/checks.py" seed "$1" en
}

tc_wait_tabs() {
    local name=$1 expected_json=$2
    tc_atspi wait-tabs --expected "$expected_json" > "$case_dir/$name.json"
}

tc_prompt_point() {
    local image=$1 answer=$2 size width height left top point x y
    local path="$case_dir/$image.png" crop="$case_dir/$image-dialog.png"
    [[ $(xdotool getactivewindow) == "$yard_window" ]] || return 1
    timeout 8s import -window "$yard_window" -resize 200% "$path" || return
    size=$(identify -ping -format '%w %h' "$path") || return
    read -r width height <<< "$size"
    # Centered GPUI prompt dialog measures ~954x182 at 200% scale; keep generous margins.
    local crop_w=1120 crop_h=400
    (( crop_w > width )) && crop_w=$width
    (( crop_h > height )) && crop_h=$height
    left=$(( (width - crop_w) / 2 ))
    top=$(( (height - crop_h) / 2 ))
    (( left >= 0 && top >= 0 )) || return 1
    convert "$path" -crop "${crop_w}x${crop_h}+${left}+${top}" +repage -colorspace Gray -depth 8 "PNG8:$crop" || return
    point=$(tc_check prompt tesseract "$crop" "$answer") || return
    [[ $point =~ ^[0-9]+\ [0-9]+$ ]] || return 1
    read -r x y <<< "$point"
    printf '%s %s\n' "$((x + left / 2))" "$((y + top / 2))"
}

tc_answer() {
    local image=$1 answer=$2 point x y
    point=$(wait_until 10 tc_prompt_point "$image" "$answer")
    read -r x y <<< "$point"
    [[ $(xdotool getactivewindow) == "$yard_window" ]]
    timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
    printf '%s.png: clicked %s at (%s, %s) in XID %s\n' "$image-dialog" "$answer" "$x" "$y" "$yard_window"
}

tc_case() {
    local all_tabs='["Alpha","Beta","gamma","Ask first","Keep open","A tab title that is too long to fit in the tab bar"]'
    local no_ask='["Alpha","Beta","gamma","Keep open","A tab title that is too long to fit in the tab bar"]'
    local no_ask_alpha='["Beta","gamma","Keep open","A tab title that is too long to fit in the tab bar"]'
    local no_ask_alpha_beta='["gamma","Keep open","A tab title that is too long to fit in the tab bar"]'

    tc_seed "$case_dir/home"
    export "$tour_variable=titles"
    start_app
    unset "$tour_variable"

    tc_wait_tabs tabs-initial "$all_tabs"
    shot initial

    # 1. gamma is required: ctrl+w is refused with INFO inside tab-close{node=gamma, by=key}.
    tc_atspi click-tab --name 'gamma' >/dev/null
    tc_key ctrl+w
    trace tab-close --field node=gamma --field by=key
    tc_wait_tabs tabs-after-gamma "$all_tabs"

    # 2. Ask first prompts "Close this tab?": Cancel keeps it open.
    tc_atspi click-tab --name 'Ask first' >/dev/null
    tc_key ctrl+w
    trace tab-close --field node=ask --field by=key --event-field extension=layout_tour --message prompted --level DEBUG
    shot ask-prompt-cancel
    tc_answer ask-prompt-cancel Cancel
    trace tab-close --field node=ask --field by=key --message 'tab close refused' --level INFO --event-field node=ask
    tc_wait_tabs tabs-after-ask-cancel "$all_tabs"

    # 3. Ask first again: Close removes the tab.
    tc_key ctrl+w
    trace tab-close --field node=ask --field by=key --event-field extension=layout_tour --message prompted --level DEBUG --minimum 2
    shot ask-prompt-close
    tc_answer ask-prompt-close Close
    trace tab-close --field node=ask --field by=key --message 'tab close' --level DEBUG --event-field node=ask
    tc_wait_tabs tabs-after-ask-close "$no_ask"

    # 4. Keep open always refuses ctrl+w.
    tc_atspi click-tab --name 'Keep open' >/dev/null
    tc_key ctrl+w
    trace tab-close --field node=refuse --field by=key --message 'tab close refused' --level INFO --event-field node=refuse
    tc_wait_tabs tabs-after-refuse "$no_ask"

    # 5. Close Alpha and Beta so ctrl+shift+t restores multiple tabs at their places.
    tc_atspi click-tab --name 'Alpha' >/dev/null
    tc_key ctrl+w
    trace tab-close --field node=alpha --field by=key --message 'tab close' --level DEBUG --event-field node=alpha
    tc_wait_tabs tabs-after-alpha-close "$no_ask_alpha"

    tc_atspi click-tab --name 'Beta' >/dev/null
    tc_key ctrl+w
    trace tab-close --field node=beta --field by=key --message 'tab close' --level DEBUG --event-field node=beta
    tc_wait_tabs tabs-after-beta-close "$no_ask_alpha_beta"

    # 6. ctrl+shift+t restores Beta, Alpha, then Ask first at their places, then logs no closed tabs.
    tc_key ctrl+shift+t
    trace tab-reopen --message 'tab reopened' --level DEBUG --event-field node=beta
    tc_wait_tabs tabs-after-reopen-1 "$no_ask_alpha"

    tc_key ctrl+shift+t
    trace tab-reopen --message 'tab reopened' --level DEBUG --event-field node=alpha
    tc_wait_tabs tabs-after-reopen-2 "$no_ask"

    tc_key ctrl+shift+t
    trace tab-reopen --message 'tab reopened' --level DEBUG --event-field node=ask
    tc_wait_tabs tabs-after-reopen-3 "$all_tabs"

    tc_key ctrl+shift+t
    trace tab-reopen --message 'no closed tabs' --level INFO
    tc_wait_tabs tabs-after-reopen-4 "$all_tabs"
    shot reopened

    tc_close_clean
    tc_check trace "$case_dir"
}

prepare_case() {
    run_case "$case_name" tc_case
}
