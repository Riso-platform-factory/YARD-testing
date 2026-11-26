#!/usr/bin/env bash
# Wait predicates and cleanup handlers are called by wait_until and trap.
# shellcheck disable=SC2329
set -Eeuo pipefail

scripts=$(cd -- "$(dirname -- "$0")" && pwd)
source_dir="$GITHUB_WORKSPACE/yard"
export DISPLAY=:99 XDG_SESSION_TYPE=x11 XDG_CURRENT_DESKTOP=XFCE GDK_BACKEND=x11
export LC_ALL=C.UTF-8
unset WAYLAND_DISPLAY NO_AT_BRIDGE
export YARD_LIFECYCLE=info,yard_shell=debug,yard_ui=debug,file_dialog_tour=debug,notification_tour=debug
python=/usr/bin/python3

wait_until() {
    local limit=$1
    shift
    local deadline=$((SECONDS + limit))
    until "$@"; do
        if (( SECONDS >= deadline )); then
            printf 'Timed out after %ss running %s\n' "$limit" "$*" >&2
            return 1
        fi
        sleep 0.2
    done
}

stop_process() {
    local pid=$1
    if [[ -n $pid ]]; then
        kill -TERM "$pid" 2>/dev/null || true
        for _ in {1..30}; do
            if ! kill -0 "$pid" 2>/dev/null; then break; fi
            sleep 0.1
        done
        kill -KILL "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    fi
}

cleanup_runtime() {
    local directory=$1 owner pid
    owner=$(timeout 3s gdbus call --session --dest org.freedesktop.DBus \
        --object-path /org/freedesktop/DBus \
        --method org.freedesktop.DBus.GetConnectionUnixProcessID org.freedesktop.portal.Documents \
        2>/dev/null) || owner=''
    if [[ $owner =~ uint32\ ([0-9]+) ]]; then
        pid=${BASH_REMATCH[1]}
        stop_process "$pid"
    fi
    if mountpoint -q "$XDG_RUNTIME_DIR/doc"; then
        if ! fusermount3 -u "$XDG_RUNTIME_DIR/doc" && ! fusermount -u "$XDG_RUNTIME_DIR/doc"; then
            printf '::warning::Could not unmount the document portal at %s\n' "$XDG_RUNTIME_DIR/doc"
            return 0
        fi
    fi
    rm -rf -- "$directory" || printf '::warning::Could not remove desktop runtime %s\n' "$directory"
}

trace() {
    "$python" "$scripts/results.py" trace "$case_dir" "$@"
}

a11y() {
    timeout 16s "$python" "$scripts/linux-desktop.py" a11y "$@"
}

dbus_check() {
    "$python" "$scripts/linux-desktop.py" dbus "$case_dir/dbus.log" "$@"
}

file_trace() {
    trace file-dialog --field extension=file_dialog_tour --field "kind=$dialog_kind" "$@"
}

notify_trace() {
    trace notification --field extension=notification_tour "$@"
}

shot() {
    timeout 8s import -window root "$case_dir/$1.png"
}

recognized() {
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image.png" &&
        "$python" "$scripts/results.py" ocr tesseract "$case_dir/$image.png" "$@"
}

card() {
    local image=$1
    shift
    wait_until 6 recognized "$@"
}

find_window() {
    yard_window=$(xdotool search --onlyvisible --pid "$app_pid" | sed -n '1p')
    [[ -n $yard_window ]]
}

click() {
    a11y invoke "$1" --pid "$app_pid"
    printf 'AT-SPI invoked YARD button %s\n' "$1"
}

start_app() {
    export YARD_HOME="$case_dir/home"
    mkdir -p "$YARD_HOME"
    (cd "$source_dir" && exec "$CARGO_TARGET_DIR/debug/yard" dev) >stdout.log 2>stderr.log &
    app_pid=$!
    trace window-open --timeout 40
    wait_until 20 find_window
    timeout 6s xdotool windowactivate --sync "$yard_window"
}

chooser() {
    dialog_window=$(xdotool search --onlyvisible --name "^$dialog_title$" | sed -n '1p')
    [[ -n $dialog_window ]]
}

chosen() {
    local path
    local args=()
    for path in "$@"; do
        args+=(--path "$path")
    done
    file_trace --message chosen "${args[@]}"
    card card "$@"
}

portal_interface() {
    gdbus introspect --session --dest org.freedesktop.portal.Desktop \
        --object-path /org/freedesktop/portal/desktop 2>/dev/null
}

portal_ready() {
    portal_interface | grep -F 'interface org.freedesktop.portal.FileChooser' > /dev/null
}

portal_without_chooser() {
    local interfaces
    interfaces=$(portal_interface) || return 1
    [[ $interfaces != *'interface org.freedesktop.portal.FileChooser'* ]]
}

file_case() {
    local label dialog_kind=open dialog_title='Open File' dialog_window tour=$case_name
    local fixture="$case_dir/fixtures"
    mkdir -p "$fixture"
    case "$case_name" in
        open|cancel|no-portal) label='Open file'; tour=open ;;
        open-many) label='Open files' ;;
        folders) label='Open folders'; dialog_title='Open Folder' ;;
        mixed) label='Open files and folders'; dialog_title='Open Folder' ;;
        save|overwrite)
            label='Choose save path'; tour=save; dialog_kind=save; dialog_title='Save File'
            export HOME="$case_dir/yard-save-home"
            mkdir -p "$HOME"
            ;;
    esac

    export FILE_DIALOG_TOUR=$tour
    monitor "interface='org.freedesktop.portal.FileChooser'" \
        "interface='org.freedesktop.portal.Request'" "type='error'"
    start_app
    click "$label"
    file_trace --message shown

    if [[ $case_name == no-portal ]]; then
        file_trace --level ERROR --message 'could not show file dialog:'
        wait_until 5 grep -Ein 'error.*could not show file dialog:' home/logs/yard.log
        card card cancelled
        return
    fi

    wait_until 12 chooser
    timeout 6s xdotool windowactivate --sync "$dialog_window"
    printf 'Observed native GTK chooser %s\n' "$dialog_title"
    shot chooser
    case "$case_name" in
        open)
            touch "$fixture/alpha.txt"
            a11y select 'YARD test open' --window "$dialog_title"
            a11y select alpha.txt --window "$dialog_title"
            shot selection
            a11y invoke Select --window "$dialog_title"
            chosen "$fixture/alpha.txt"
            ;;
        open-many|folders|mixed)
            local first=alpha second=bravo
            if [[ $case_name == open-many ]]; then
                first=alpha.txt; second=bravo.txt
                touch "$fixture/$first" "$fixture/$second"
            else
                mkdir "$fixture/$first" "$fixture/$second"
            fi
            if [[ $case_name == mixed ]]; then
                file_trace --level WARN --message 'showing a folder chooser'
            fi
            # GTK's location entry stayed active after Return on the runner.
            # A sidebar bookmark navigates without triggering chooser acceptance.
            a11y select "YARD test $case_name" --window "$dialog_title"
            a11y name "$first" --window "$dialog_title"
            a11y name "$second" --window "$dialog_title"
            shot fixture-folder
            a11y select "$first" --window "$dialog_title"
            a11y select "$second" --window "$dialog_title" --extend
            shot selection
            a11y invoke Open --window "$dialog_title"
            chosen "$fixture/$first" "$fixture/$second"
            ;;
        cancel)
            xdotool key --clearmodifiers Escape
            file_trace --level INFO --message cancelled
            card card cancelled
            ;;
        save|overwrite)
            a11y entry Untitled.txt --window "$dialog_title"
            a11y name "$(basename -- "$HOME")" --window "$dialog_title"
            printf 'GTK chooser shows Untitled.txt in %s\n' "$HOME"
            if [[ $case_name == save ]]; then
                a11y invoke Save --window "$dialog_title"
                chosen "$HOME/Untitled.txt"
                [[ ! -e $HOME/Untitled.txt ]] || { echo 'Save unexpectedly wrote Untitled.txt'; return 1; }
                printf 'No file exists at %s\n' "$HOME/Untitled.txt"
            else
                printf 'fixture contents\n' > "$HOME/existing.txt"
                a11y entry Untitled.txt --window "$dialog_title" --set-text existing.txt
                a11y entry existing.txt --window "$dialog_title"
                a11y invoke Save --window "$dialog_title"
                a11y name Replace --window "$dialog_title" --prompt-contains existing.txt
                shot confirmation
                a11y invoke Replace --window "$dialog_title" --prompt-contains existing.txt
                chosen "$HOME/existing.txt"
                [[ $(cat "$HOME/existing.txt") == 'fixture contents' ]] ||
                    { echo 'Existing file contents changed'; return 1; }
                printf 'Confirmed Replace and the fixture contents survived\n'
            fi
            ;;
    esac
    wait_until 5 test -f home/logs/yard.log
    if grep -Ein 'error.*could not show file dialog:' home/logs/yard.log; then
        return 1
    fi
    printf 'yard.log contains no chooser error\n'
}

monitor_ready() {
    grep -q 'member=NameAcquired' "$case_dir/dbus.log"
}

monitor() {
    dbus-monitor --session "$@" >dbus.log 2>dbus-monitor.log &
    monitor_pid=$!
    wait_until 5 monitor_ready
}

displayed() {
    local actual
    actual=$(dunstctl count displayed)
    [[ $actual == "$1" ]]
}

post() {
    local label=$1 tag=$2 count=$3 title=$4 body=$5
    shift 5
    local actions=0
    if [[ $tag == message ]]; then actions=2; fi
    click "$label"
    notify_trace --field "tag=$tag" --field kind=show --message posted \
        --event-field "title=$title" --event-field "actions=$actions" --minimum "$count"
    notification_id=$(dbus_check post "$title" "$body" --require default "$@")
}

response() {
    local tag=$1 action=$2 transport=$3 label=$4
    if [[ $transport == default ]]; then
        dunstctl action 0
    else
        printf '%s\n' "$label" > "$desktop_dir/want-action"
        dunstctl context
    fi
    dbus_check action "$notification_id" "$transport"
    trace notification-response --field extension=notification_tour --field "tag=$tag" \
        --field "action=$action" --message handled
    card "card-${action:-body}" "last response: ${action:-body}, tag $tag"
    dunstctl close-all
    wait_until 4 displayed 0
}

other_window_ready() {
    other_window=$(xdotool search --onlyvisible --class '^YardFocusTest$' | sed -n '1p')
    [[ -n $other_window ]]
}

notification_case() {
    local notification_id other_window=
    dunstctl close-all
    wait_until 4 displayed 0
    monitor "interface='org.freedesktop.Notifications'" "type='method_return'"
    # zlog gives ZED_LOG and the CI default precedence over YARD_LOG.
    export YARD_LOG=trace ZED_LOG=trace
    export NOTIFICATION_TOUR=${case_name%-post}
    NOTIFICATION_TOUR=${NOTIFICATION_TOUR%-activation}
    if [[ $case_name == in-front ]]; then export NOTIFICATION_TOUR=away; fi
    if [[ $case_name == away ]]; then
        xterm -class YardFocusTest -T 'YARD focus test' -e sleep 600 > other-window.log 2>&1 &
        other_pid=$!
        wait_until 8 other_window_ready
        printf 'Observed mapped focus-test xterm, X11 window %s\n' "$other_window"
    fi
    start_app
    case "$case_name" in
        simple-post|simple-activation)
            post Post hello 1 Hello 'From the notification tour'
            wait_until 4 displayed 1
            shot toast
            if [[ $case_name == simple-activation ]]; then response hello '' default ''; fi
            ;;
        actions-post|actions-activation)
            local action label transport index=0
            for action in reply read body; do
                index=$((index + 1))
                post 'Post with buttons' message "$index" 'New message' 'Reply, or mark it read' \
                    --require gpui-action-0 --require Reply --require gpui-action-1 --require 'Mark read'
                wait_until 4 displayed 1
                shot "toast-$action"
                if [[ $case_name == actions-post ]]; then break; fi
                case "$action" in
                    reply) transport=gpui-action-0; label=Reply ;;
                    read) transport=gpui-action-1; label='Mark read' ;;
                    body) transport=default; label=; action= ;;
                esac
                response message "$action" "$transport" "$label"
            done
            ;;
        replace)
            local i ids=()
            for i in 1 2 3; do
                post 'Post count' counter "$i" Counter "Count $i"
                ids+=("$notification_id")
                wait_until 4 displayed "$i"
                shot "count-$i"
            done
            if [[ ${ids[0]} == "${ids[1]}" || ${ids[0]} == "${ids[2]}" || ${ids[1]} == "${ids[2]}" ]]; then
                printf 'Dunst reused a notification id: %s\n' "${ids[*]}"
                return 1
            fi
            printf 'Dunst displayed three distinct notification IDs: %s\n' "${ids[*]}"
            ;;
        dismiss)
            post Post dismissable 1 Dismissable 'Dismiss me from the tour'
            wait_until 4 displayed 1
            shot before-dismiss
            click Dismiss
            notify_trace --field tag=dismissable --field kind=dismiss --message dismissed
            dbus_check absent CloseNotification
            [[ $(dunstctl count displayed) == 1 ]] || { echo 'Notification no longer displayed'; return 1; }
            shot after-dismiss
            printf 'Dunst still displays one notification after Dismiss\n'
            dbus_check expired "$notification_id" --timeout 40
            wait_until 4 displayed 0
            ;;
        away|in-front)
            click 'Post in five seconds'
            if [[ $case_name == away ]]; then
                timeout 6s xdotool windowactivate --sync "$other_window"
                [[ $(xdotool getactivewindow) == "$other_window" ]]
                trace notification-tour-away --level INFO --message 'posted: no window is in front'
                notify_trace --field tag=away --field kind=show --message posted
                dbus_check post 'While you were away' 'Posted from the tour'
                wait_until 4 displayed 1
                shot toast
                timeout 6s xdotool windowactivate --sync "$yard_window"
                card card posted
            else
                trace notification-tour-away --level INFO --message 'not posted: a window is in front'
                [[ $(xdotool getactivewindow) == "$yard_window" ]]
                card card 'not posted: a window is in front'
                dbus_check absent Notify
                wait_until 4 displayed 0
            fi
            ;;
    esac
}

cleanup_case() {
    local status=$?
    if (( status )); then shot failure || true; fi
    stop_process "$app_pid"
    stop_process "$monitor_pid"
    stop_process "$other_pid"
    stop_process "$portal_pid"
}

configure_accessibility() {
    gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus \
        --method org.freedesktop.DBus.Properties.Set org.a11y.Status IsEnabled '<true>'
    gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus \
        --method org.a11y.Bus.GetAddress
}

case_body() (
    set -Eeuo pipefail
    local feature=$1
    app_pid='' monitor_pid='' other_pid='' portal_pid=''
    trap cleanup_case EXIT
    trap 'printf "Failed at linux.sh line %s (exit %s)\n" "$LINENO" "$?" >&2' ERR
    cd "$case_dir"
    if [[ $case_name == no-portal ]]; then
        configure_accessibility
        /usr/libexec/xdg-desktop-portal --verbose --replace >portal.log 2>&1 &
        portal_pid=$!
        wait_until 10 portal_without_chooser
        portal_interface >portal-interfaces.txt
        printf 'Isolated portal has no FileChooser interface\n'
    fi
    if [[ $feature == file ]]; then file_case; else notification_case; fi
)

run_case() {
    local feature=$1 case_name=$2 status
    local case_dir="$RESULTS/$case_name"
    mkdir -p "$case_dir"
    echo "Running $feature / $case_name"
    set +e
    if [[ $case_name == no-portal ]]; then
        dbus-run-session -- bash "$scripts/linux.sh" --no-portal > "$case_dir/checks.txt" 2>&1
        status=$?
    else
        case_body "$feature" > "$case_dir/checks.txt" 2>&1
        status=$?
    fi
    set -e
    if (( status == 0 )); then
        printf 'PASS\nAll checks passed. See checks.txt for trace and OS evidence.\n' > "$case_dir/result.txt"
    else
        printf 'FAIL\n%s\n' "$(tail -n 8 "$case_dir/checks.txt")" > "$case_dir/result.txt"
    fi
}

run_feature() {
    local feature=$1 commit=$2 name
    shift 2
    if ! (cd "$source_dir" && git checkout --detach "$commit" &&
          cargo build --locked --package yard --features dev) > "$RESULTS/build-$feature.log" 2>&1; then
        for name; do
            mkdir -p "$RESULTS/$name"
            printf 'BLOCKED\nCheckout or build failed. See build-%s.log.\n' "$feature" > "$RESULTS/$name/result.txt"
        done
        return
    fi
    for name; do
        if [[ $feature == file && $name != no-portal && $portal_available == no ]]; then
            mkdir -p "$RESULTS/$name"
            printf 'BLOCKED\nGTK FileChooser portal did not register. See portal.log and portal-gtk.log.\n' \
                > "$RESULTS/$name/result.txt"
        else
            run_case "$feature" "$name"
        fi
    done
}

case "${1:-}" in
    --no-portal)
        case_name=no-portal
        case_dir="$RESULTS/$case_name"
        export XDG_CURRENT_DESKTOP=none XDG_CONFIG_HOME="$case_dir/portal-config"
        isolated_dir=$(mktemp -d "$RUNNER_TEMP/yard-no-portal.XXXXXXXX")
        export XDG_RUNTIME_DIR="$isolated_dir/runtime"
        trap 'cleanup_runtime "$isolated_dir"' EXIT
        mkdir -m 700 "$XDG_RUNTIME_DIR"
        mkdir -p "$XDG_CONFIG_HOME/xdg-desktop-portal"
        printf '[preferred]\ndefault=none\n' > "$XDG_CONFIG_HOME/xdg-desktop-portal/portals.conf"
        dbus-update-activation-environment XDG_CONFIG_HOME XDG_CURRENT_DESKTOP XDG_RUNTIME_DIR
        case_body file
        exit
        ;;
    --session) ;;
    *)
        mkdir -p "$RESULTS"
        exec dbus-run-session -- bash "$scripts/linux.sh" --session
        ;;
esac

desktop_dir=$(mktemp -d "$RUNNER_TEMP/yard-desktop.XXXXXXXX")
export XDG_RUNTIME_DIR="$desktop_dir/runtime" XDG_CONFIG_HOME="$desktop_dir/config"
mkdir -m 700 "$XDG_RUNTIME_DIR"
mkdir -p "$XDG_CONFIG_HOME/xdg-desktop-portal"
printf '[preferred]\ndefault=gtk\n' > "$XDG_CONFIG_HOME/xdg-desktop-portal/portals.conf"
mkdir -p "$XDG_CONFIG_HOME/gtk-3.0"
for fixture_case in open open-many folders mixed; do
    mkdir -p "$RESULTS/$fixture_case/fixtures"
    printf 'file://%s/%s/fixtures YARD test %s\n' "$RESULTS" "$fixture_case" "$fixture_case"
done > "$XDG_CONFIG_HOME/gtk-3.0/bookmarks"

# Xorg dummy and xfwm4 mirror YARD's runner checks and support Mesa Vulkan on X11.
cat > "$desktop_dir/xorg.conf" <<'CONF'
Section "Device"
  Identifier "dummy"
  Driver "dummy"
  VideoRam 256000
EndSection
Section "Monitor"
  Identifier "monitor"
  HorizSync 5.0-1000.0
  VertRefresh 5.0-200.0
  Modeline "1920x1080" 173.00 1920 2048 2248 2576 1080 1083 1088 1120
EndSection
Section "Screen"
  Identifier "screen"
  Device "dummy"
  Monitor "monitor"
  DefaultDepth 24
  SubSection "Display"
    Depth 24
    Modes "1920x1080"
  EndSubSection
EndSection
CONF
# The runner user owns the redirected console log.
# shellcheck disable=SC2024
sudo Xorg "$DISPLAY" -noreset -nolisten tcp -config "$desktop_dir/xorg.conf" \
    -logfile "$RESULTS/xorg.log" > "$RESULTS/xorg-console.log" 2>&1 &
xorg_pid=$!
wm_pid='' gtk_pid='' desktop_portal_pid='' dunst_pid=''
cleanup_desktop() {
    stop_process "$dunst_pid"
    stop_process "$desktop_portal_pid"
    stop_process "$gtk_pid"
    stop_process "$wm_pid"
    stop_process "$xorg_pid"
    cleanup_runtime "$desktop_dir"
}
trap cleanup_desktop EXIT
display_ready() { xdpyinfo >/dev/null 2>&1; }
wm_ready() { xprop -root _NET_SUPPORTING_WM_CHECK | grep -q 'window id'; }
wait_until 15 display_ready
dbus-update-activation-environment DISPLAY XDG_RUNTIME_DIR XDG_CURRENT_DESKTOP XDG_CONFIG_HOME \
    XDG_SESSION_TYPE GDK_BACKEND
xfwm4 --compositor=on --replace > "$RESULTS/xfwm4.log" 2>&1 &
wm_pid=$!
wait_until 15 wm_ready
awk -F\" '/^PRETTY_NAME=/{print $2 ". Xorg (X11) with xfwm4 and GTK portal."}' \
    /etc/os-release > "$RESULTS/system.txt"
configure_accessibility > "$RESULTS/accessibility.log" 2>&1
/usr/libexec/xdg-desktop-portal-gtk > "$RESULTS/portal-gtk.log" 2>&1 &
gtk_pid=$!
/usr/libexec/xdg-desktop-portal --verbose --replace > "$RESULTS/portal.log" 2>&1 &
desktop_portal_pid=$!

portal_available=yes
if ! wait_until 15 portal_ready; then
    portal_available=no
fi
run_feature file "$FILE_COMMIT" open open-many folders mixed save overwrite cancel no-portal

cat > "$desktop_dir/dunst-menu" <<'MENU'
#!/bin/sh
label=$(cat "$(dirname "$0")/want-action")
awk -v label="$label" 'index($0, "#" label " (") == 1 { print; exit }'
MENU
chmod +x "$desktop_dir/dunst-menu"
cat > "$desktop_dir/dunstrc" <<CONF
[global]
    dmenu = $desktop_dir/dunst-menu
    follow = none
    format = "<b>%s</b>\n%b\n%a"
    notification_limit = 5
    stack_duplicates = false
[urgency_low]
    timeout = 30s
[urgency_normal]
    timeout = 30s
CONF
dunst -conf "$desktop_dir/dunstrc" > "$RESULTS/dunst.log" 2>&1 &
dunst_pid=$!
dunst_ready() {
    gdbus call --session --dest org.freedesktop.Notifications \
        --object-path /org/freedesktop/Notifications \
        --method org.freedesktop.Notifications.GetServerInformation 2>/dev/null | grep -qi dunst
}
if wait_until 10 dunst_ready; then
    run_feature notification "$NOTIFICATION_COMMIT" simple-post simple-activation actions-post actions-activation replace dismiss away in-front
else
    for name in simple-post simple-activation actions-post actions-activation replace dismiss away in-front; do
        mkdir -p "$RESULTS/$name"
        printf 'BLOCKED\nDunst did not register as the notification service. See dunst.log.\n' > "$RESULTS/$name/result.txt"
    done
fi
exit 0
