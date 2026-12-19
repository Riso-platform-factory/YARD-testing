# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

a11y_prefs_check() {
    "$python" "$feature_root/a11y-preferences/checks.py" "$@"
}

a11y_prefs_shot_1x() {
    timeout 8s import -window "$yard_window" "$case_dir/$1.png"
}

a11y_prefs_panel_ocr() {
    local image=$1
    shift
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image-2x.png" &&
        timeout 6s convert "$case_dir/$image-2x.png" -crop 1260x800+0+0 +repage -colorspace gray "$case_dir/$image-panel.png" &&
        a11y_prefs_check panel-ocr tesseract "$case_dir/$image-panel.png" "$@"
}

a11y_prefs_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

a11y_prefs_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers alt+F4
    wait_until 15 a11y_prefs_exited
    wait "$app_pid" || true
    app_pid=''
}

a11y_prefs_wait_panel() {
    local image=$1
    shift
    wait_until 8 a11y_prefs_panel_ocr "$image" "$@"
}

a11y_prefs_wait_color() {
    local image=$1 hex=$2
    a11y_prefs_shot_1x "$image" && a11y_prefs_check panel-color "$case_dir/$image.png" linux 1.0 "$hex" 14
}

a11y_prefs_input_bounds() {
    timeout 12s "$python" - "$app_pid" <<'PY'
import gi, sys, time
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, GLib
Atspi.init()
pid = int(sys.argv[1])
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
                if node.get_role() in (Atspi.Role.ENTRY, Atspi.Role.TEXT):
                    comp = node.get_component_iface()
                    if comp is not None:
                        b = comp.get_extents(Atspi.CoordType.SCREEN)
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
raise SystemExit("Could not find TextInput bounds via AT-SPI")
PY
}

a11y_prefs_portal_contrast() {
    gdbus call --session --dest org.freedesktop.portal.Desktop \
        --object-path /org/freedesktop/portal/desktop \
        --method org.freedesktop.portal.Settings.Read \
        org.freedesktop.appearance contrast 2>&1 || true
}

a11y_prefs_case() {
    local home="$case_dir/home"
    case "$case_name" in
        a11y-prefs-inactive)
            unset "$tour_variable"
            start_app
            sleep 0.4
            a11y absent 'Show toast' --pid "$app_pid"
            a11y_prefs_check trace inactive "$home"
            ;;
        a11y-prefs-high-contrast)
            local s_dark='{"theme":{"mode":"dark"}}'
            local s_hc_dark='{"theme":{"mode":"dark"},"accessibility":{"high_contrast":"on"}}'
            local s_hc_light='{"theme":{"mode":"light"},"accessibility":{"high_contrast":"on"}}'
            a11y_prefs_check write-settings "$home" "$s_dark"
            export "$tour_variable=on"
            start_app
            trace a11y-prefs-tour-init
            trace a11y-preferences --field source=portal
            a11y_prefs_wait_panel one-dark 'theme\W+one dark' 'high contrast\W+off'
            wait_until 6 a11y_prefs_wait_color one-dark '#2f343e'

            a11y_prefs_check write-settings "$home" "$s_hc_dark"
            trace a11y-apply --field high_contrast=True
            trace color-snapshot --field 'theme=Dark High Contrast'
            a11y_prefs_wait_panel hc-dark 'theme\W+dark high contrast' 'high contrast\W+on'
            wait_until 6 a11y_prefs_wait_color hc-dark '#000000'
            a11y_prefs_check check-settings "$home" "$s_hc_dark"

            a11y_prefs_check write-settings "$home" "$s_hc_light"
            trace color-snapshot --field 'theme=Light High Contrast'
            a11y_prefs_wait_panel hc-light 'theme\W+light high contrast' 'high contrast\W+on'
            wait_until 6 a11y_prefs_wait_color hc-light '#ffffff'
            a11y_prefs_check check-settings "$home" "$s_hc_light"

            a11y_prefs_check write-settings "$home" "$s_dark"
            trace a11y-apply --field high_contrast=False --minimum 2
            trace color-snapshot --field 'theme=One Dark' --minimum 2
            a11y_prefs_wait_panel restored 'theme\W+one dark' 'high contrast\W+off'
            wait_until 6 a11y_prefs_wait_color restored '#2f343e'
            ;;
        a11y-prefs-system-hc)
            if ! command -v gsettings >/dev/null 2>&1; then
                printf 'gsettings is unavailable on this runner to toggle system high contrast.\n' >&2
                return 77
            fi
            local probe_before probe_after
            a11y_orig_hc=$(gsettings get org.gnome.desktop.a11y.interface high-contrast 2>/dev/null || true)
            if [[ -z $a11y_orig_hc ]]; then
                printf 'gsettings schema org.gnome.desktop.a11y.interface high-contrast is unavailable on this runner.\n' >&2
                return 77
            fi
            restore_hc_cleanup() {
                cleanup_case
                if [[ -n ${a11y_orig_hc:-} ]]; then
                    gsettings set org.gnome.desktop.a11y.interface high-contrast "$a11y_orig_hc" >/dev/null 2>&1 || true
                fi
            }
            trap restore_hc_cleanup EXIT
            gsettings set org.gnome.desktop.a11y.interface high-contrast false
            sleep 0.3
            probe_before=$(a11y_prefs_portal_contrast)
            gsettings set org.gnome.desktop.a11y.interface high-contrast true
            sleep 0.3
            probe_after=$(a11y_prefs_portal_contrast)
            gsettings set org.gnome.desktop.a11y.interface high-contrast false
            sleep 0.3
            printf 'Portal contrast probe: before=%s after=%s\n' "$probe_before" "$probe_after"
            if [[ $probe_before == "$probe_after" || $probe_after != *'uint32 1'* ]]; then
                printf 'xdg-desktop-portal-gtk on this runner did not reflect org.gnome.desktop.a11y.interface high-contrast on org.freedesktop.appearance contrast (%s -> %s).\n' \
                    "$probe_before" "$probe_after" >&2
                return 77
            fi

            a11y_prefs_check write-settings "$home" '{"theme":{"mode":"dark"},"accessibility":{"high_contrast":"system"}}'
            export "$tour_variable=on"
            start_app
            trace a11y-preferences --field source=portal
            a11y_prefs_wait_panel sys-off 'theme\W+one dark' 'high contrast\W+off'
            wait_until 6 a11y_prefs_wait_color sys-off '#2f343e'

            gsettings set org.gnome.desktop.a11y.interface high-contrast true
            trace a11y-apply --field high_contrast=True
            trace color-snapshot --field 'theme=Dark High Contrast'
            a11y_prefs_wait_panel sys-on 'theme\W+dark high contrast' 'high contrast\W+on'
            wait_until 6 a11y_prefs_wait_color sys-on '#000000'

            gsettings set org.gnome.desktop.a11y.interface high-contrast false
            trace a11y-apply --field high_contrast=False --minimum 2
            trace color-snapshot --field 'theme=One Dark' --minimum 2
            a11y_prefs_wait_panel sys-restored 'theme\W+one dark' 'high contrast\W+off'
            wait_until 6 a11y_prefs_wait_color sys-restored '#2f343e'
            ;;
        a11y-prefs-reduce-motion)
            local s_on='{"theme":{"mode":"dark"},"accessibility":{"reduce_motion":"on"}}'
            local s_off='{"theme":{"mode":"dark"},"accessibility":{"reduce_motion":"off"}}'
            a11y_prefs_check write-settings "$home" "$s_on"
            export "$tour_variable=on"
            start_app
            trace a11y-apply --field high_contrast=False --field reduce_motion=True --field text_scale=1.0
            a11y_prefs_wait_panel rm-on 'reduced motion\W+on'

            # Click the TextInput directly (S47 Activity Bar shifts Tab order and page open
            # already focuses the first control) and confirm the caret stays steady across 1.1s.
            local crop cx cy
            crop=$(a11y_prefs_input_bounds)
            printf 'TextInput screen crop: %s\n' "$crop"
            read -r cx cy < <("$python" -c 'import re, sys; w, h, x, y = map(int, re.findall(r"\d+", sys.argv[1])); print(x + w // 2, y + h // 2)' "$crop")
            timeout 5s xdotool mousemove "$cx" "$cy" click 1
            sleep 0.35
            timeout 8s import -window root -crop "$crop" "$case_dir/caret-rm-1.png"
            sleep 0.55
            timeout 8s import -window root -crop "$crop" "$case_dir/caret-rm-2.png"
            sleep 0.55
            timeout 8s import -window root -crop "$crop" "$case_dir/caret-rm-3.png"
            a11y_prefs_check caret steady "$case_dir/caret-rm-1.png" "$case_dir/caret-rm-2.png" "$case_dir/caret-rm-3.png"

            # Show toast and verify it appears immediately.
            click 'Show toast'
            trace toast-show --field kind=info
            a11y name 'Accessibility preferences tour' --pid "$app_pid"
            shot toast-rm-on

            # Turn reduce_motion off and verify the caret blinks again.
            a11y_prefs_check write-settings "$home" "$s_off"
            trace a11y-apply --field reduce_motion=False
            a11y_prefs_wait_panel rm-off 'reduced motion\W+off'
            timeout 5s xdotool mousemove "$cx" "$cy" click 1
            sleep 0.25
            local frames=() idx
            for idx in 1 2 3 4 5 6 7 8; do
                timeout 8s import -window root -crop "$crop" "$case_dir/caret-blink-$idx.png"
                frames+=("$case_dir/caret-blink-$idx.png")
                sleep 0.22
            done
            a11y_prefs_check caret blinking "${frames[@]}"
            ;;
        a11y-prefs-text-scale)
            a11y_prefs_check write-settings "$home" '{"theme":{"mode":"dark"}}'
            export "$tour_variable=on"
            start_app
            trace a11y-preferences --field source=portal
            sleep 0.5
            a11y_prefs_check trace linux-text-scale-unsupported "$home"
            a11y_prefs_wait_panel scale-default 'text scale\W+100%'
            a11y_prefs_check write-settings "$home" '{"theme":{"mode":"dark"},"accessibility":{"text_scale":"off"}}'
            sleep 0.4
            a11y_prefs_wait_panel scale-off 'text scale\W+100%'
            ;;
    esac
    a11y_prefs_close_clean
}

prepare_case() {
    run_case "$case_name" a11y_prefs_case
}
