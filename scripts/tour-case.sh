# shellcheck shell=bash
tour_spec() {
    "$python" "$scripts/tour-case.py" "$feature_root/$slug/feature.json" "$case_name" "$@"
}

tour_caption() {
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/step-$index.png"
    "$python" "$scripts/tour-observe.py" "$case_dir/step-$index.png" "$1" --pid "$app_pid"
}

tour_case() {
    export "$tour_variable=$(tour_spec value)"
    start_app
    trace "$(tour_spec init)"
    card initial "$(tour_spec title)"
    tour_steps
    if declare -F tour_native_check >/dev/null; then tour_native_check; fi
    shot final
    tour_spec privacy --home "$case_dir/home"
}

tour_clipboard_length() {
    # Count bytes directly, including the final newline. Never log the copied text.
    local size
    size=$(timeout 5s xclip -selection clipboard -target UTF8_STRING -out | wc -c) || return 1
    (( size > 1 )) || return 1
    printf '%s\n' "$size" > "$case_dir/$1-length.txt"
}

tour_steps() {
    local steps kind value index=0 after=0
    steps=$(tour_spec steps)
    [[ -n $steps ]] || return 0
    while IFS=$'\t' read -r kind value; do
        case "$kind" in
            click|select|combobox|focus|key|type|pointer|content_click|edit|double_click|wheel_up|wheel_down|drag_inside|drag_past|copy_length)
                after=$(wc -l < "$case_dir/home/logs/lifecycle.jsonl") ;;
        esac
        case "$kind" in
            click) click "$value" ;;
            select) a11y select "$value" --pid "$app_pid" ;;
            edit|double_click|wheel_up|wheel_down|drag_inside|drag_past) a11y "$kind" "$value" --pid "$app_pid" ;;
            copy_length)
                # Replace any previous selection with a one-byte sentinel.
                printf '?' | timeout 5s xclip -selection clipboard -in
                timeout 5s xdotool key --clearmodifiers ctrl+c
                wait_until 8 tour_clipboard_length "$value" ;;
            combobox) a11y select "$value" --pid "$app_pid" --role 'combo box' ;;
            focus) timeout 16s "$python" "$feature_root/app-menu-bar/linux-atspi.py" click --pid "$app_pid" --wid "$yard_window" --name "$value" >/dev/null ;;
            pointer) timeout 16s "$python" "$feature_root/app-menu-bar/linux-atspi.py" click --pid "$app_pid" --wid "$yard_window" --name "$value" --role 'tree item' >/dev/null ;;
            content_click) timeout 16s "$python" "$scripts/tour-controls.py" "$app_pid" "$value" ;;
            key) timeout 5s xdotool key --clearmodifiers "$value" ;;
            type) timeout 5s xdotool type --clearmodifiers -- "$value" ;;
            screen) wait_until 10 tour_caption "$value" ;;
            checkpoint) tour_checkpoint "$value" ;;
            trace) tour_spec check --home "$case_dir/home" --step "$index" --after "$after" ;;
            *) printf 'Unknown tour step\n' >&2; return 1 ;;
        esac
        index=$((index + 1))
    done < <(printf '%s\n' "$steps")
}

prepare_case() { run_case "$case_name" tour_case; }
