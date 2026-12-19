# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

colors_check() {
    "$python" "$feature_root/theme-color-registry/checks.py" "$@"
}

colors_shot_and_check() {
    local image=$1
    shift
    timeout 8s import -window "$yard_window" "$case_dir/$image.png" &&
        colors_check swatches "$case_dir/$image.png" linux 1.0 "$@"
}

colors_wait() {
    local image=$1
    shift
    wait_until 6 colors_shot_and_check "$image" "$@"
}

colors_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

colors_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers alt+F4
    wait_until 15 colors_exited
    wait "$app_pid" || true
    app_pid=''
}

colors_case() {
    local home="$case_dir/home"
    case "$case_name" in
        colors-inactive)
            unset "$tour_variable"
            start_app
            sleep 0.4
            colors_check logs inactive "$home"
            ;;
        colors-defaults)
            colors_check write-settings "$home" '{"theme":{"mode":"dark"}}'
            export "$tour_variable=on"
            start_app
            trace colors-tour-init
            trace color-register --field extension=colors_tour --field count=2
            trace color-snapshot --field 'theme=One Dark'
            colors_wait defaults '#47679e' '#1e3a8a' '#47679e'
            ;;
        colors-overrides)
            colors_check write-settings "$home" '{"theme":{"mode":"dark"}}'
            export "$tour_variable=on"
            start_app
            trace color-register --field extension=colors_tour --field count=2
            colors_wait initial '#47679e' '#1e3a8a' '#47679e'

            colors_check write-settings "$home" '{"theme":{"mode":"dark","color_customizations":{"border_focused":"#f97316"}}}'
            trace color-snapshot --field 'theme=One Dark' --minimum 2
            colors_wait orange '#f97316' '#1e3a8a' '#f97316'

            colors_check write-settings "$home" '{"theme":{"mode":"dark","color_customizations":{"border_focused":"#f97316","[One Dark]":{"colors_tour.badge":"#16a34a"}}}}'
            trace color-snapshot --field 'theme=One Dark' --minimum 3
            colors_wait scoped '#f97316' '#16a34a' '#f97316'

            colors_check write-settings "$home" '{"theme":{"mode":"dark"}}'
            trace color-snapshot --field 'theme=One Dark' --minimum 4
            colors_wait reset '#47679e' '#1e3a8a' '#47679e'
            colors_check logs no-values "$home"
            ;;
        colors-invalid-and-light)
            colors_check write-settings "$home" '{"theme":{"mode":"dark","color_customizations":{"border_focused":"#f97316","[One Dark]":{"colors_tour.badge":"#16a34a"},"background":"not-a-color","colors_tour.missing":"#000"}}}'
            export "$tour_variable=on"
            start_app
            trace color-snapshot --field 'theme=One Dark'
            colors_wait dark-with-invalid '#f97316' '#16a34a' '#f97316'

            colors_check write-settings "$home" '{"theme":{"mode":"light","color_customizations":{"border_focused":"#f97316","[One Dark]":{"colors_tour.badge":"#16a34a"},"background":"not-a-color","colors_tour.missing":"#000"}}}'
            trace color-snapshot --field 'theme=One Light'
            colors_wait light '#2563eb' '#dbeafe' '#f97316'
            colors_check logs warnings "$home"
            ;;
    esac
    colors_close_clean
}

prepare_case() {
    run_case "$case_name" colors_case
}
