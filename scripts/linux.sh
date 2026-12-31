#!/usr/bin/env bash
# Wait predicates and cleanup handlers are called by wait_until and trap.
# shellcheck disable=SC2329
set -Eeuo pipefail

scripts=$(cd -- "$(dirname -- "$0")" && pwd)
source_dir="$GITHUB_WORKSPACE/yard"
export DISPLAY=:99 XDG_SESSION_TYPE=x11 XDG_CURRENT_DESKTOP=XFCE GDK_BACKEND=x11
export LC_ALL=C.UTF-8
unset WAYLAND_DISPLAY NO_AT_BRIDGE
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

# Crop from fresh AT-SPI bounds on every attempt; never OCR a stale frame once.
# Arguments after -- are passed unchanged to the feature's existing OCR check.
atspi_frame_ocr() {
    local feature=$1 image=$2 operation=$3
    shift 3
    local -a crop_args=() native_args=(--pid "$app_pid")
    while (( $# )) && [[ $1 != -- ]]; do
        crop_args+=("$1")
        shift
    done
    [[ ${1:-} == -- ]] || { printf 'Missing OCR argument separator\n' >&2; return 1; }
    shift
    if [[ $feature == app-menu-bar && -n ${yard_window:-} ]]; then
        native_args+=(--wid "$yard_window")
    fi
    "$python" "$scripts/atspi_frame.py" --shot "$image" --timeout 8 -- \
        "$python" "$feature_root/$feature/linux-atspi.py" "$operation" \
        "${crop_args[@]}" --out "$image" "${native_args[@]}" --check \
        "$python" "$feature_root/$feature/checks.py" ocr tesseract "$image" "$@"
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
    local home=${case_home:-$case_dir/home}
    "$python" "$scripts/results.py" trace "$case_dir" --home "$home" "$@"
}

a11y() {
    timeout 16s "$python" "$scripts/linux-desktop.py" a11y "$@"
}

dbus_check() {
    "$python" "$scripts/linux-desktop.py" dbus "$case_dir/dbus.log" "$@"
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
    if [[ ${yard_platform_home:-no} == yes ]]; then
        unset YARD_HOME
    else
        export YARD_HOME="${case_home:-$case_dir/home}"
        mkdir -p "$YARD_HOME"
    fi
    local launch_args=()
    if [[ ${yard_no_dev:-no} != yes ]]; then launch_args+=(dev); fi
    (cd "$source_dir" && exec "$CARGO_TARGET_DIR/debug/${yard_binary:-yard}" "${launch_args[@]}" "$@") >stdout.log 2>stderr.log &
    app_pid=$!
    trace window-open --timeout 40
    wait_until 20 find_window
    timeout 6s xdotool windowactivate --sync "$yard_window"
}

chooser() {
    dialog_window=$(xdotool search --onlyvisible --name "^$dialog_title$" | sed -n '1p')
    [[ -n $dialog_window ]]
}

observe_chooser() {
    local dialog_title=$1 dialog_window
    wait_until 12 chooser
    timeout 6s xdotool windowactivate --sync "$dialog_window"
    printf 'Observed native GTK chooser %s\n' "$dialog_title"
    shot chooser
}

confirm_chooser_overwrite() {
    local dialog_title=$1 previous=$2 replacement=$3
    a11y entry "$previous" --window "$dialog_title" --set-text "$replacement"
    a11y entry "$replacement" --window "$dialog_title"
    a11y invoke Save --window "$dialog_title"
    a11y name Replace --window "$dialog_title" --prompt-contains "$replacement"
    shot confirmation
    a11y invoke Replace --window "$dialog_title" --prompt-contains "$replacement"
}

portal_interface() {
    gdbus introspect --session --dest org.freedesktop.portal.Desktop \
        --object-path /org/freedesktop/portal/desktop 2>/dev/null
}

portal_ready() {
    portal_interface | grep -F 'interface org.freedesktop.portal.FileChooser' > /dev/null
}

has_portal() { [[ $portal_available == yes ]]; }

portal_without_chooser() {
    local interfaces
    interfaces=$(portal_interface) || return 1
    [[ $interfaces != *'interface org.freedesktop.portal.FileChooser'* ]]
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


activate_notification() {
    local transport=$1 label=$2
    if [[ $transport == default ]]; then
        dunstctl action 0
    else
        printf '%s\n' "$label" > "$desktop_dir/want-action"
        dunstctl context
    fi
}

start_isolated_portal() {
    configure_accessibility
    /usr/libexec/xdg-desktop-portal --verbose --replace >portal.log 2>&1 &
    portal_pid=$!
    wait_until 10 portal_without_chooser
    portal_interface >portal-interfaces.txt
    printf 'Isolated portal has no FileChooser interface\n'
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
    app_pid='' monitor_pid='' other_pid='' portal_pid=''
    trap cleanup_case EXIT
    trap 'printf "Failed in case at line %s (exit %s)\n" "$LINENO" "$?" >&2' ERR
    cd "$case_dir"
    if [[ -n ${2:-} ]]; then "$2"; fi
    "$1"
)

block_case() {
    mkdir -p "$RESULTS/$1"
    printf 'BLOCKED\n%s\n' "$2" > "$RESULTS/$1/result.txt"
}

run_case() {
    local case_name=$1 test=$2 isolated=${3:-} status
    local case_dir="$RESULTS/$case_name"
    mkdir -p "$case_dir"
    echo "Running $slug / $case_name"
    set +e
    if [[ -n $isolated ]]; then
        dbus-run-session -- bash "$scripts/linux.sh" --isolated "$slug" "$tour_variable" "$case_name" "$isolated" "$test" \
            > "$case_dir/checks.txt" 2>&1
        status=$?
    else
        case_body "$test" > "$case_dir/checks.txt" 2>&1
        status=$?
    fi
    set -e
    if (( status == 0 )); then
        printf 'PASS\nAll checks passed. See checks.txt for trace and OS evidence.\n' > "$case_dir/result.txt"
    elif (( status == 77 )); then
        block_case "$case_name" "$(tail -n 8 "$case_dir/checks.txt")"
    else
        printf 'FAIL\n%s\n' "$(tail -n 8 "$case_dir/checks.txt")" > "$case_dir/result.txt"
    fi
}


isolated_portal_case() {
    export XDG_CURRENT_DESKTOP=none XDG_CONFIG_HOME="$case_dir/portal-config"
    isolated_dir=$(mktemp -d "$RUNNER_TEMP/yard-isolated-portal.XXXXXXXX")
    export XDG_RUNTIME_DIR="$isolated_dir/runtime"
    trap 'cleanup_runtime "$isolated_dir"' EXIT
    mkdir -m 700 "$XDG_RUNTIME_DIR"
    mkdir -p "$XDG_CONFIG_HOME/xdg-desktop-portal"
    printf '[preferred]\ndefault=none\n' > "$XDG_CONFIG_HOME/xdg-desktop-portal/portals.conf"
    dbus-update-activation-environment XDG_CONFIG_HOME XDG_CURRENT_DESKTOP XDG_RUNTIME_DIR
    case_body "$1" start_isolated_portal
}

load_case_file() {
    # shellcheck source=/dev/null
    source "$feature_root/$slug/linux.sh"
}

run_feature() {
    local slug=$1 commit=$2 build_log=$3 tour_variable=$4 case_name
    local lifecycle
    lifecycle=$("$python" "$scripts/features.py" lifecycle --feature "$slug")
    local -x YARD_LIFECYCLE="info,yard_shell=debug,yard_ui=debug$lifecycle"
    local feature_build_script=''
    local yard_binary=yard yard_no_dev=no
    # The sourced feature reads its tour variable through Bash dynamic scope.
    : "$tour_variable"
    shift 4
    before_feature_build() { :; }
    prepare_case() { return 1; }
    if [[ $tour_variable != - ]]; then load_case_file; fi
    if ! before_feature_build "$@"; then return; fi
    if [[ $built_commit != "$commit" || -n $feature_build_script ]]; then
        built_commit=''
        if ! (cd "$source_dir" && git checkout --detach "$commit" &&
              { if [[ -n $feature_build_script ]]; then
                    "$python" "$feature_build_script"
                elif [[ $tour_variable != - ]]; then
                    cargo build --locked --package yard --features dev
                fi; }) \
                > "$RESULTS/build-$build_log.log" 2>&1; then
            for case_name; do
                block_case "$case_name" "Checkout or build failed. See build-$build_log.log."
            done
            return
        fi
        if [[ $tour_variable != - && -z $feature_build_script ]]; then built_commit=$commit; fi
    fi
    if [[ $tour_variable == - ]]; then
        "$python" "$feature_root/$slug/checks.py" "$source_dir" "$RESULTS"
        return
    fi
    for case_name; do prepare_case; done
}

dunst_ready() {
    gdbus call --session --dest org.freedesktop.Notifications \
        --object-path /org/freedesktop/Notifications \
        --method org.freedesktop.Notifications.GetServerInformation 2>/dev/null | grep -qi dunst
}

start_dunst() {
    if [[ -z $dunst_pid ]]; then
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
    fi
    wait_until 10 dunst_ready
}

feature_root="$scripts/../features"
case "${1:-}" in
    --isolated)
        slug=$2 tour_variable=$3 case_name=$4
        case_dir="$RESULTS/$case_name"
        load_case_file
        "$5" "$6"
        exit
        ;;
    --session) ;;
    *)
        mkdir -p "$RESULTS"
        exec dbus-run-session -- bash "$scripts/linux.sh" --session
        ;;
esac

plan=$("$python" "$scripts/features.py" linux)
lifecycle=$("$python" "$scripts/features.py" lifecycle)
export YARD_LIFECYCLE="info,yard_shell=debug,yard_ui=debug$lifecycle"

desktop_dir=$(mktemp -d "$RUNNER_TEMP/yard-desktop.XXXXXXXX")
export XDG_RUNTIME_DIR="$desktop_dir/runtime" XDG_CONFIG_HOME="$desktop_dir/config"
mkdir -m 700 "$XDG_RUNTIME_DIR"
mkdir -p "$XDG_CONFIG_HOME/xdg-desktop-portal"
printf '[preferred]\ndefault=gtk\n' > "$XDG_CONFIG_HOME/xdg-desktop-portal/portals.conf"
# Prepare selected feature fixtures before opening any native dialog.
while read -r slug _commit _build_log tour_variable _cases; do
    [[ $tour_variable != - ]] || continue
    prepare_feature() { :; }
    load_case_file
    prepare_feature
done <<< "$plan"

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


# Run ignored profile-lock prompt cases only after X11, the WM and the
# session bus are ready, before any feature can change the pinned checkout.
(cd "$source_dir" && "$python" "$scripts/startup-tests.py" desktop)

built_commit=''
while read -r -a feature; do
    run_feature "${feature[@]}"
done <<< "$plan"
exit 0
