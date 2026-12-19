# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

icons_check() {
    "$python" "$feature_root/icon-registry/checks.py" "$@"
}

icons_shot_1x() {
    timeout 8s import -window "$yard_window" "$case_dir/$1.png"
}

icons_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

icons_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers alt+F4
    wait_until 15 icons_exited
    wait "$app_pid" || true
    app_pid=''
}

icons_control_crop() {
    local label=$1 out=$2 crop
    crop=$(timeout 12s "$python" - "$app_pid" "$label" <<'PY'
import gi, sys, time
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib
Atspi.init()
pid, wanted = int(sys.argv[1]), sys.argv[2]
deadline = time.monotonic() + 6
while time.monotonic() < deadline:
    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if not app or app.get_process_id() != pid:
            continue
        stack = [app]
        while stack:
            node = stack.pop()
            try:
                if (node.get_name() or "") == wanted and node.get_role_name() == 'push button':
                    comp = node.get_component_iface()
                    if comp is not None:
                        b = comp.get_extents(Atspi.CoordType.WINDOW)
                        if b.width > 0 and b.height > 0:
                            print(f"{b.width}x{b.height}+{b.x}+{b.y}")
                            raise SystemExit(0)
                for c in range(node.get_child_count()):
                    ch = node.get_child_at_index(c)
                    if ch is not None:
                        stack.append(ch)
            except GLib.Error:
                continue
    time.sleep(0.15)
raise SystemExit(f"AT-SPI bounds not found for {wanted!r}")
PY
)
    timeout 8s import -window "$yard_window" -crop "$crop" "$case_dir/$out.png"
}

icons_case() {
    local home="$case_dir/home"
    case "$case_name" in
        icons-inactive)
            unset "$tour_variable"
            start_app
            sleep 0.4
            icons_check logs inactive "$home"
            ;;
        icons-theme-tint)
            icons_check write-settings "$home" '{"theme":{"mode":"dark"}}'
            export "$tour_variable=on"
            start_app
            trace icons-tour-init
            trace icon-register --field extension=icons_tour --field name=beacon --message 'registered icon'
            trace icon-register --field extension=icons_tour --field name=orbit --message 'registered icon'
            trace product-icon-theme-register --field extension=icons_tour --field 'theme=Tour Outline'
            trace product-icon-themes-finish
            sleep 0.3
            icons_shot_1x dark

            icons_check write-settings "$home" '{"theme":{"mode":"light"}}'
            trace theme-apply --field mode=light --field 'theme=One Light' --message applied
            sleep 0.3
            icons_shot_1x light
            icons_check theme-tint "$case_dir/dark.png" "$case_dir/light.png" linux 1.0
            ;;
        icons-product-theme)
            icons_check write-settings "$home" '{"theme":{"mode":"dark"}}'
            export "$tour_variable=on"
            start_app
            trace icons-tour-init
            sleep 0.3
            icons_shot_1x before
            icons_control_crop 'Show toast' btn-before
            icons_control_crop 'Close Beacon' tab-close-before

            icons_check write-settings "$home" '{"theme":{"mode":"dark","product_icon_theme":"Tour Outline"}}'
            trace product-icon-theme-apply --field 'theme=Tour Outline' --message 'applied product icon theme'
            sleep 0.3
            icons_shot_1x outline
            icons_control_crop 'Show toast' btn-outline
            icons_control_crop 'Close Beacon' tab-close-outline

            click 'Show toast'
            trace toast-show --field kind=info
            a11y name 'Product icons are active' --pid "$app_pid"
            a11y name Dismiss --pid "$app_pid"
            shot toast-outline
            click Dismiss

            icons_check write-settings "$home" '{"theme":{"mode":"dark","product_icon_theme":"Default"}}'
            trace product-icon-theme-apply --field theme=Default --message 'applied product icon theme'
            sleep 0.3
            icons_shot_1x restored
            icons_control_crop 'Show toast' btn-restored
            icons_control_crop 'Close Beacon' tab-close-restored

            icons_check product-theme "$case_dir/before.png" "$case_dir/outline.png" "$case_dir/restored.png" linux 1.0
            icons_check crop-diff "$case_dir/btn-before.png" "$case_dir/btn-outline.png" "$case_dir/btn-restored.png" 'Show toast button'
            icons_check crop-diff "$case_dir/tab-close-before.png" "$case_dir/tab-close-outline.png" "$case_dir/tab-close-restored.png" 'Close Beacon tab button'
            ;;
        icons-unknown-theme)
            icons_check write-settings "$home" '{"theme":{"mode":"dark","product_icon_theme":"Nothing"}}'
            export "$tour_variable=on"
            start_app
            trace product-icon-theme-apply --field theme=Nothing --message 'applied product icon theme'
            sleep 0.3
            icons_shot_1x unknown
            icons_check verify-default-dark "$case_dir/unknown.png" linux 1.0
            icons_check logs unknown-theme "$home"
            ;;
        icons-settings-editor)
            icons_check write-settings "$home" '{"theme":{"mode":"dark"}}'
            export "$tour_variable=on"
            start_app
            timeout 5s xdotool key --clearmodifiers ctrl+comma
            trace settings-editor-open --message opened
            "$python" "$feature_root/settings-page/linux-a11y.py" "$app_pid" open "$case_dir/settings-open-atspi.json"
            a11y select Appearance --pid "$app_pid" --role 'list item'
            a11y select 'Product icon theme' --pid "$app_pid" --role 'combo box'
            a11y name Default --pid "$app_pid" --role 'check menu item'
            a11y name 'Tour Outline' --pid "$app_pid" --role 'check menu item'
            shot product-icon-dropdown
            timeout 5s xdotool key --clearmodifiers Escape
            ;;
    esac
    icons_close_clean
}

prepare_case() {
    run_case "$case_name" icons_case
}
