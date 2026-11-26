# shellcheck shell=bash
# Called by the desktop frame.
# shellcheck disable=SC2154,SC2329
notify_trace() {
    trace notification --field extension=notification_tour "$@"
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
    activate_notification "$transport" "$label"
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
    local tour=${case_name%-post}
    tour=${tour%-activation}
    if [[ $case_name == in-front ]]; then tour=away; fi
    export "$tour_variable=$tour"
    if [[ $case_name == away ]]; then
        xterm -class YardFocusTest -T 'YARD focus test' -e sleep 600 > other-window.log 2>&1 &
        # The frame stops this process during case cleanup.
        # shellcheck disable=SC2034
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


before_feature_build() {
    if ! start_dunst; then
        local name
        for name; do
            block_case "$name" 'Dunst did not register as the notification service. See dunst.log.'
        done
        return 1
    fi
}

prepare_case() {
    run_case "$case_name" notification_case
}
