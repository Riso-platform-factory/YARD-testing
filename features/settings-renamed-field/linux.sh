# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

renamed_check() {
    "$python" "$feature_root/$slug/checks.py" "$@"
}

renamed_snapshot() {
    local path="$case_dir/$1-native.json"
    timeout 8s "$python" "$feature_root/http-client/native-status.py" "$app_pid" "$path" &&
        renamed_check view "$path" "$1"
}

renamed_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

renamed_case() {
    local value
    renamed_check seed "$case_dir/home"
    value=$("$python" "$scripts/tour-case.py" "$feature_root/$slug/feature.json" "$case_name" value)
    export "$tour_variable=$value"
    start_app
    trace settings-tour --field case=write
    wait_until 10 renamed_snapshot before
    shot before
    renamed_check disk "$YARD_HOME" before
    trace settings-register --field section=settings_tour --level WARN --message 'deprecated settings field'
    renamed_check startup "$YARD_HOME"

    click 'size +1'
    trace settings-write --field section=settings_tour --field field=size --message written
    wait_until 10 renamed_snapshot after
    shot after
    renamed_check disk "$YARD_HOME" after

    timeout 5s xdotool key --clearmodifiers ctrl+q
    wait_until 15 renamed_exited
    wait "$app_pid"
    app_pid=''
    renamed_check finish "$YARD_HOME" linux
}

prepare_case() { run_case "$case_name" renamed_case; }
