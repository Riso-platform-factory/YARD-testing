# shellcheck shell=bash
tour_spec() {
    "$python" "$scripts/tour-case.py" "$feature_root/$slug/feature.json" "$case_name" "$@"
}

tour_case() {
    export "$tour_variable=$(tour_spec value)"
    start_app
    trace "$(tour_spec init)"
    card initial "$(tour_spec title)"
    local kind value index=0 after=0
    while IFS=$'\t' read -r kind value; do
        case "$kind" in
            click|focus|key|type) after=$(wc -l < "$case_dir/home/logs/lifecycle.jsonl") ;;
        esac
        case "$kind" in
            click) click "$value" ;;
            focus) timeout 16s "$python" "$feature_root/app-menu-bar/linux-atspi.py" click --pid "$app_pid" --wid "$yard_window" --name "$value" >/dev/null ;;
            key) timeout 5s xdotool key --clearmodifiers "$value" ;;
            type) timeout 5s xdotool type --clearmodifiers -- "$value" ;;
            screen) card "step-$index" "$value" ;;
            trace) tour_spec check --home "$case_dir/home" --step "$index" --after "$after" ;;
            *) printf 'Unknown tour step\n' >&2; return 1 ;;
        esac
        index=$((index + 1))
    done < <(tour_spec steps)
    shot final
    tour_spec privacy --home "$case_dir/home"
}

prepare_case() { run_case "$case_name" tour_case; }
