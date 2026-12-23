# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

themes_check() {
    "$python" "$feature_root/vscode-themes/checks.py" "$@"
}

themes_shot_and_check() {
    local image=$1 swatch=$2 bg=$3
    timeout 8s import -window "$yard_window" "$case_dir/$image.png" &&
        themes_check pixels "$case_dir/$image.png" linux 1.0 "$swatch" "$bg"
}

themes_wait() {
    wait_until 8 themes_shot_and_check "$@"
}

themes_case() {
    local home="$case_dir/home" label
    case "$case_name" in
        themes-plain-shell-text)
            printf 'BLOCKED: Theme tour exposes UI-kit Label/Headline/StatusLine text and swatches; no reachable plain GPUI shell text label isolates root text-colour inheritance.\n'
            return 77
            ;;
        themes-derived-accents)
            themes_check seed-derived "$home"
            export "$tour_variable=on"
            start_app
            trace theme-apply --field mode=light --field 'theme=Round22 Light' --message applied
            card derived-theme 'Registered themes'
            timeout 8s import -window "$yard_window" "$case_dir/derived-theme-crop.png"
            themes_check derived-pixels "$case_dir/derived-theme-crop.png"
            themes_check derived-logs "$home"
            ;;
        themes-inactive)
            unset "$tour_variable"
            start_app
            sleep 0.4
            themes_check logs inactive "$home"
            ;;
        themes-bundled-and-ext)
            themes_check write-settings "$home" '{"theme":{"mode":"dark","dark":"Dark Modern"}}'
            export "$tour_variable=on"
            start_app
            trace themes-tour-init
            trace theme-register --field extension=themes_tour
            trace theme-apply --field mode=dark --field 'theme=Dark Modern' --message applied
            themes_wait dark-modern '#444444' '#1f1f1f'

            themes_check write-settings "$home" '{"theme":{"mode":"dark","dark":"Themes Tour VS Code"}}'
            trace theme-apply --field mode=dark --field 'theme=Themes Tour VS Code' --message applied
            trace color-snapshot --field 'theme=Themes Tour VS Code'
            themes_wait ext-vscode '#3ba4cb' '#182d3b'

            themes_check write-settings "$home" '{"theme":{"mode":"light","light":"Themes Tour Zed"}}'
            trace theme-apply --field mode=light --field 'theme=Themes Tour Zed' --message applied
            trace color-snapshot --field 'theme=Themes Tour Zed'
            themes_wait ext-zed '#c06c4a' '#f4ebe7'

            themes_check logs no-missing-dark-modern "$home"
            ;;
        themes-settings-dropdowns)
            themes_check write-settings "$home" '{"theme":{"mode":"dark"}}'
            export "$tour_variable=on"
            start_app
            timeout 5s xdotool key --clearmodifiers ctrl+comma
            trace settings-editor-open --message opened
            "$python" "$feature_root/settings-page/linux-a11y.py" "$app_pid" open "$case_dir/settings-open-atspi.json"
            a11y select Appearance --pid "$app_pid" --role 'list item'

            a11y select Dark --pid "$app_pid" --role 'combo box'
            for label in 'Dark+' 'Dark Modern' 'Dark High Contrast (High Contrast)' 'One Dark' 'Themes Tour VS Code'; do
                a11y name "$label" --pid "$app_pid" --role 'check menu item'
            done
            shot dark-dropdown
            timeout 5s xdotool key --clearmodifiers Escape
            a11y absent 'Themes Tour VS Code' --pid "$app_pid"

            a11y select Light --pid "$app_pid" --role 'combo box'
            for label in 'Light+' 'Light Modern' 'Light High Contrast (High Contrast)' 'One Light' 'Themes Tour Zed'; do
                a11y name "$label" --pid "$app_pid" --role 'check menu item'
            done
            shot light-dropdown
            timeout 5s xdotool key --clearmodifiers Escape
            ;;
        themes-live-reload)
            themes_check write-settings "$home" '{"theme":{"mode":"dark"}}'
            export "$tour_variable=on"
            start_app
            trace themes-watch --message started

            local mine_v1='{"name":"Mine","type":"dark","colors":{"editor.background":"#221133"},"yard.colors":{"themes_tour.swatch":"#e11d48"}}'
            local mine_v2='{"name":"Mine","type":"dark","colors":{"editor.background":"#113322"},"yard.colors":{"themes_tour.swatch":"#e11d48"}}'
            themes_check write-theme "$home" mine.json "$mine_v1"
            trace themes-reconcile --field added=1 --field changed=0 --field removed=0
            themes_check write-settings "$home" '{"theme":{"mode":"dark","dark":"Mine"}}'
            trace color-snapshot --field theme=Mine
            themes_wait mine-added '#e11d48' '#221133'

            themes_check write-theme "$home" mine.json "$mine_v2"
            trace themes-reconcile --field added=0 --field changed=1 --field removed=0
            trace color-snapshot --field theme=Mine --minimum 2
            themes_wait mine-edited '#e11d48' '#113322'

            themes_check remove-theme "$home" mine.json
            trace themes-reconcile --field removed=1
            trace color-snapshot --field 'theme=One Dark' --minimum 2
            themes_wait mine-removed '#444444' '#3b414d'

            themes_check write-theme "$home" mine.json "$mine_v2"
            trace themes-reconcile --field added=1 --minimum 2
            trace color-snapshot --field theme=Mine --minimum 3
            themes_wait mine-restored '#e11d48' '#113322'
            themes_check logs missing-mine "$home"
            ;;
    esac
}

prepare_case() {
    run_case "$case_name" themes_case
}
