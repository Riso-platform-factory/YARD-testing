# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
close_check() {
    "$python" "$feature_root/close-guard/checks.py" "$@"
}

close_capture() {
    local image=$1
    shift
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image.png" &&
        close_check screen tesseract "$case_dir/$image.png" "$@"
}

close_screen() {
    wait_until 10 close_capture "$@" >/dev/null
    printf '%s.png: observed %s\n' "$1" "${*:2}"
}

close_click() {
    local image=$1 label=$2 point x y
    shift 2
    point=$(wait_until 10 close_capture "$image" "$label" "$@")
    [[ $point =~ ^[0-9]+\ [0-9]+$ ]] || {
        printf 'No screen coordinates for %s\n' "$label" >&2
        return 1
    }
    read -r x y <<< "$point"
    timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
    printf 'Clicked %s at (%s, %s) in XID %s\n' "$label" "$x" "$y" "$yard_window"
}

close_focus() {
    timeout 5s xdotool windowactivate --sync "$yard_window"
}

close_exited() {
    ! kill -0 "$app_pid" 2>/dev/null
}

close_exit() {
    wait_until 15 close_exited
    wait "$app_pid"
    app_pid=''
}

close_title_button() {
    local width insets left=0 right=0 top=0 x y
    close_focus
    shot "before-close-$((close_clicks + 1))"
    width=$(xdotool getwindowgeometry --shell "$yard_window" | sed -n 's/^WIDTH=//p')
    insets=$(xprop -id "$yard_window" _GTK_FRAME_EXTENTS | sed -n 's/^.*= //p')
    if [[ $insets =~ ^([0-9]+),[[:space:]]*([0-9]+),[[:space:]]*([0-9]+), ]]; then
        left=${BASH_REMATCH[1]}
        right=${BASH_REMATCH[2]}
        top=${BASH_REMATCH[3]}
    fi
    # GPUI's X11 client title bar has 12 px side padding and a 20 px close button.
    x=$((width - right - 22))
    y=$((top + 17))
    timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
    close_clicks=$((close_clicks + 1))
    if ! trace window-control --field action=close --message closing --level DEBUG --minimum "$close_clicks" --timeout 3; then
        if close_exited; then
            printf 'The app exited without recording a drawn close action.\n' >&2
            return 1
        fi
        printf 'X11 click at (%s, %s) did not reach a YARD-drawn close control (frame inset left=%s, right=%s, top=%s).\n' "$x" "$y" "$left" "$right" "$top" >&2
        return 77
    fi
}

close_other_window() {
    second_window=$(xdotool search --onlyvisible --pid "$app_pid" | awk -v first="$first_window" '$0 != first && !seen++')
    [[ -n $second_window ]]
}

close_edit() {
    close_focus
    close_screen "$1-ready" ready Edit 'New window'
    close_click "$1-edit" Edit
    close_screen "$1-edited" edited
    trace window-edited --field extension=close_tour --field edited=True --minimum "$2"
}

close_prompt_point() {
    local image=$1 answer=$2 size width height left top point x y
    local path="$case_dir/$image.png" crop="$case_dir/$image-dialog.png"
    [[ $(xdotool getactivewindow) == "$yard_window" ]] || return 1
    timeout 8s import -window "$yard_window" -resize 200% "$path" || return
    size=$(identify -ping -format '%w %h' "$path") || return
    read -r width height <<< "$size"
    # OCR the centered GPUI dialog without the dimmed tour card or other window content.
    left=$(( (width - 680) / 2 ))
    top=$(( (height - 400) / 2 ))
    (( left >= 0 && top >= 0 )) || return 1
    convert "$path" -crop "680x400+${left}+${top}" +repage -colorspace Gray -depth 8 "PNG8:$crop" || return
    point=$(close_check prompt tesseract "$crop" "$answer") || return
    [[ $point =~ ^[0-9]+\ [0-9]+$ ]] || return 1
    read -r x y <<< "$point"
    printf '%s %s\n' "$((x + left / 2))" "$((y + top / 2))"
}

close_answer() {
    local image=$1 answer=$2 point x y
    point=$(wait_until 10 close_prompt_point "$image" "$answer")
    read -r x y <<< "$point"
    [[ $(xdotool getactivewindow) == "$yard_window" ]]
    timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
    printf '%s.png: observed Save changes? with all three answers. Clicked %s at (%s, %s) in XID %s\n' \
        "$image-dialog" "$answer" "$x" "$y" "$yard_window"
}

close_quit() {
    close_focus
    timeout 5s xdotool key --clearmodifiers ctrl+q
}

close_cancel() {
    close_title_button
    close_answer close-prompt Cancel
    trace window-close-request --field intent=CloseWindow --message cancelled --level INFO --event-field extension=close_tour
    close_screen after-cancel edited '!Save changes?'
}

close_case() {
    local tour=on close_clicks=0 first_window second_window=''
    case "$case_name" in
        cancel-mode) tour=cancel ;;
        turned-off) close_check prepare "$case_dir/home" ;;
    esac
    export "$tour_variable=$tour"
    start_app
    first_window=$yard_window
    case "$case_name" in
        edit)
            close_edit first 1
            ;;
        close-cancel|close-save-last)
            close_edit first 1
            close_cancel
            if [[ $case_name == close-save-last ]]; then
                close_title_button
                close_answer retry-prompt Save
                close_exit
                trace close-tour-save --field delayed=True --message saving --level DEBUG
                close_check verify "$YARD_HOME" "$case_name"
            fi
            ;;
        quit-two-windows)
            close_screen before-new ready
            close_click new-window 'New window'
            wait_until 15 close_other_window
            close_edit first 1
            yard_window=$second_window
            close_edit second 2
            close_quit
            close_answer first-quit-focused "Don't Save"
            yard_window=$first_window
            close_answer first-quit-other Cancel
            trace app-quit --message cancelled --level INFO
            close_focus
            close_screen first-still-open edited '!Save changes?'
            yard_window=$second_window
            close_focus
            close_screen second-still-open edited '!Save changes?'
            close_quit
            close_answer retry-quit-focused "Don't Save"
            yard_window=$first_window
            close_answer retry-quit-other "Don't Save"
            close_exit
            trace app-quit --message quitting --level DEBUG
            close_check verify "$YARD_HOME" "$case_name"
            ;;
        cancel-mode)
            close_title_button
            trace close-tour-guard --field intent=CloseWindow --message 'always cancelling' --level INFO
            trace window-close-request --field intent=CloseWindow --message cancelled --level INFO --event-field extension=close_tour
            close_screen after-close '!Save changes?'
            close_quit
            trace close-tour-guard --field intent=Quit --message 'always cancelling' --level INFO
            trace app-quit --message cancelled --level INFO
            close_screen after-quit '!Save changes?'
            ;;
        turned-off)
            trace extension-init --field extension=close_tour --message 'turned off' --level INFO
            close_screen off '!New window' '!Edit' '!Save' '!Save changes?'
            close_title_button
            close_exit
            close_check verify "$YARD_HOME" "$case_name"
            ;;
    esac
}

prepare_case() {
    if [[ $case_name != no-errors ]]; then
        run_case "$case_name" close_case
    fi
}
