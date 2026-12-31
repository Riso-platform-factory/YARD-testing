# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
source "$scripts/tour-case.sh"

tour_checkpoint() {
    ta_wait_notes_inner "notes-$1" --checkpoint "$1"
}

ta_atspi() {
    timeout 16s "$python" "$feature_root/text-area/linux-atspi.py" "$@" --pid "$app_pid"
}

ta_check() {
    "$python" "$feature_root/text-area/checks.py" "$@"
}

ta_key() {
    timeout 5s xdotool key --clearmodifiers "$@"
}

ta_type() {
    timeout 8s xdotool type --delay 30 --clearmodifiers "$1"
}

ta_start() {
    local enabled=${1:-}
    if [[ -n $enabled ]]; then
        export "$tour_variable=$enabled"
    else
        unset "$tour_variable"
    fi
    start_app
}

ta_ocr_notes() {
    local image=$1 extra=${2:-0}
    shift 2
    atspi_frame_ocr text-area "$case_dir/$image.png" crop --name Notes --scale 200 --extra-bottom "$extra" -- "$@"
}

ta_wait_notes_ocr() {
    local image=$1 extra=${2:-0}
    shift 2
    ta_ocr_notes "$image" "$extra" "$@"
}

ta_ocr_notes_inner() {
    local image=$1
    shift
    atspi_frame_ocr text-area "$case_dir/$image.png" crop --name Notes --scale 200 --ocr-prep -- "$@"
}

ta_wait_notes_inner() {
    local image=$1
    shift
    ta_ocr_notes_inner "$image" "$@"
}

ta_ocr_notes_below() {
    local image=$1 below=${2:-44}
    shift 2
    atspi_frame_ocr text-area "$case_dir/$image.png" crop --name Notes --scale 200 --below "$below" -- "$@"
}

ta_wait_notes_below() {
    local image=$1 below=${2:-44}
    shift 2
    ta_ocr_notes_below "$image" "$below" "$@"
}

ta_wait_notes_focused() {
    local want=$1
    ta_check_focus() {
        local info
        info=$(ta_atspi find --name Notes) || return 1
        "$python" -c 'import json, sys; raise SystemExit(0 if bool(json.loads(sys.argv[1])["focused"]) is (sys.argv[2] == "true") else 1)' "$info" "$want"
    }
    wait_until 8 ta_check_focus
}

ta_window_inactive() {
    local active
    active=$(timeout 5s xdotool getactivewindow 2>/dev/null || true)
    [[ $active != "$yard_window" ]]
}

ta_window_active() {
    local active
    active=$(timeout 5s xdotool getactivewindow 2>/dev/null || true)
    [[ $active == "$yard_window" ]]
}

ta_case() {
    local info ro_info bx by bw bh cx cy after
    case "$case_name" in
        ta-caret-blink)
            ta_start 1
            trace text-area-tour-init
            ta_wait_notes_focused false

            # Start unfocused: no caret blink line in 2 s.
            after=$(ta_check trace-count "$case_dir/home")
            sleep 2
            ta_check trace caret-blink "$case_dir/home" "$after" none

            # Focus Notes: at least 3 alternating lines in 3 s.
            after=$(ta_check trace-count "$case_dir/home")
            ta_atspi click --name Notes >/dev/null
            ta_wait_notes_focused true
            wait_until 3 ta_check trace caret-blink "$case_dir/home" "$after" alternating

            # Move focus to another control: no new line in 2 s.
            ta_key Tab
            ta_wait_notes_focused false
            after=$(ta_check trace-count "$case_dir/home")
            sleep 2
            ta_check trace caret-blink "$case_dir/home" "$after" none

            # Focus Notes again, then take focus away from the window.
            ta_atspi click --name Notes >/dev/null
            ta_wait_notes_focused true
            after=$(ta_check trace-count "$case_dir/home")
            wait_until 3 ta_check trace caret-blink "$case_dir/home" "$after" alternating

            timeout 5s xdotool windowminimize "$yard_window"
            wait_until 5 ta_window_inactive
            after=$(ta_check trace-count "$case_dir/home")
            sleep 2
            ta_check trace caret-blink "$case_dir/home" "$after" none

            # Bring focus back to the window: blinking starts again.
            after=$(ta_check trace-count "$case_dir/home")
            timeout 5s xdotool windowactivate --sync "$yard_window"
            wait_until 5 ta_window_active
            wait_until 3 ta_check trace caret-blink "$case_dir/home" "$after" alternating
            ;;
        text-area-select-all-keeps-view)
            ta_start "$(tour_spec value)"
            trace text-area-tour-init
            tour_steps
            ta_check trace no-leaks "$case_dir/home" 'the quick brown fox'
            ;;
        ta-inactive)
            ta_start ''
            sleep 0.4
            ta_atspi absent --name Notes >/dev/null
            ta_atspi absent --name 'Read-only sample' >/dev/null
            ta_check trace inactive "$case_dir/home"
            ;;

        ta-type-confirm-unicode)
            ta_start 1
            trace text-area-tour-init

            # Record AT-SPI EditableText status (known: YARD#25).
            ta_atspi audit-a11y --name Notes

            # Click into Notes without typing: placeholder remains visible while focused.
            ta_atspi click --name Notes >/dev/null
            sleep 0.15
            ta_wait_notes_inner notes-placeholder --present '\b\S?rite something\b'

            # Type real keys including newline, IME-free Unicode (café), and emoji (🚀).
            ta_type 'hello amber'
            ta_key Return
            ta_type 'second line caf'
            ta_key U00e9
            ta_key space
            ta_key U1f680 || true
            sleep 0.25

            trace text-area-edit --level TRACE --field kind=type --message edited
            trace text-area-edit --level TRACE --field kind=newline --message edited
            ta_check trace multibyte-type "$case_dir/home" 2

            # Confirm with Ctrl+Enter: increments Confirmed without adding a new line.
            ta_key ctrl+Return
            trace text-area-confirm --message confirmed
            trace text-area-tour-confirmed --message confirmed --event-field count=1

            ta_wait_notes_inner notes-typed --present 'hello amber' --present 'second line'
            ta_wait_notes_below notes-confirmed 76 --present 'Confirmed:\s*1'
            ta_check trace no-leaks "$case_dir/home" 'hello amber' 'second line' 'café'
            ;;

        ta-select-clipboard-undo)
            ta_start 1
            trace text-area-tour-init
            ta_atspi audit-a11y --name Notes

            ta_atspi click --name Notes >/dev/null
            sleep 0.15
            ta_type 'alpha beta'
            ta_key Return
            ta_type 'gamma delta'
            sleep 0.2

            # Select all, copy, move to end, newline, paste.
            ta_key ctrl+a
            sleep 0.1
            ta_key ctrl+c
            sleep 0.1
            ta_key ctrl+End
            ta_key Return
            ta_key ctrl+v
            trace text-area-edit --level TRACE --field kind=paste --message edited

            # Select last word and cut.
            ta_key ctrl+shift+Left
            sleep 0.1
            ta_key ctrl+x
            trace text-area-edit --level TRACE --field kind=cut --message edited

            # Undo cut, undo paste, then redo paste.
            ta_key ctrl+z
            trace text-area-edit --level TRACE --field kind=undo --message history
            ta_key ctrl+z
            trace text-area-edit --level TRACE --field kind=undo --message history --minimum 2
            ta_key ctrl+y
            trace text-area-edit --level TRACE --field kind=redo --message history

            ta_wait_notes_ocr notes-clipboard 0 --present 'alpha beta' --present 'gamma delta'
            ta_check trace no-leaks "$case_dir/home" 'alpha beta' 'gamma delta'
            ;;

        ta-readonly-load-scroll-clear)
            ta_start 1
            trace text-area-tour-init
            ta_atspi audit-a11y --name Notes

            # Check Read-only sample refuses edits while allowing select and copy.
            ro_info=$(ta_atspi find --name 'Read-only sample')
            printf 'Read-only sample AT-SPI: %s\n' "$ro_info"
            "$python" -c '
import json, sys
d = json.loads(sys.argv[1])
if not d["read_only"] and d["editable"]:
    raise SystemExit(f"Expected Read-only sample to be read-only / non-editable: {d}")
' "$ro_info"
            ta_atspi click --name 'Read-only sample' >/dev/null
            sleep 0.15
            ta_key ctrl+a
            sleep 0.1
            ta_key ctrl+c
            sleep 0.1
            ta_type 'MUTATE'
            ta_key ctrl+x
            ta_key ctrl+v
            sleep 0.2
            ta_check trace no-edit-count "$case_dir/home" 0

            # Paste into Notes to prove copy from Read-only sample succeeded.
            ta_atspi click --name Notes >/dev/null
            sleep 0.15
            ta_key ctrl+v
            trace text-area-edit --level TRACE --field kind=paste --message edited
            ta_wait_notes_inner notes-pasted-ro --present 'This area is read-only'

            # Load 100 KB (lines), verify top is Line 1, then scroll down with mouse wheel.
            ta_atspi click --name 'Load 100 KB (lines)' --role 'push button' >/dev/null
            trace text-area-tour-load --field sample=lines --message loading
            trace text-area-set --message set
            ta_wait_notes_inner notes-lines-top --present 'Line 1'

            info=$(ta_atspi find --name Notes)
            bx=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["x"])' "$info")
            by=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["y"])' "$info")
            bw=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["w"])' "$info")
            bh=$("$python" -c 'import json,sys; print(json.loads(sys.argv[1])["bounds"]["h"])' "$info")
            cx=$((bx + bw / 2))
            cy=$((by + bh / 2))
            timeout 5s xdotool mousemove "$cx" "$cy" click 1
            sleep 0.1
            timeout 5s xdotool mousemove "$cx" "$cy" click --repeat 12 --delay 30 5
            sleep 0.25
            atspi_frame_ocr text-area "$case_dir/notes-lines-scrolled.png" crop --name Notes --scale 200 --ocr-prep -- --absent 'Line 1:'
            ta_check diff-images "$case_dir/notes-lines-top.png" "$case_dir/notes-lines-scrolled.png" 500

            # Typing after scrolling reveals caret and edits.
            ta_type 'Z'
            trace text-area-edit --level TRACE --field kind=type --message edited

            # Load 100 KB (paragraph), jump to end, and type.
            ta_atspi click --name 'Load 100 KB (paragraph)' --role 'push button' >/dev/null
            trace text-area-tour-load --field sample=paragraph --message loading
            trace text-area-set --message set --minimum 2
            ta_atspi click --name Notes >/dev/null
            ta_key ctrl+End
            ta_type '!'
            trace text-area-edit --level TRACE --field kind=type --message edited --minimum 2

            # Clear restores empty area and placeholder.
            ta_atspi click --name Clear --role 'push button' >/dev/null
            trace text-area-tour-clear --message cleared
            trace text-area-set --message set --minimum 3
            ta_wait_notes_inner notes-cleared --present '\b\S?rite something\b'
            ta_check trace no-leaks "$case_dir/home" 'MUTATE' 'This area is read-only'
            ;;
        *)
            printf 'Unknown text-area case %s\n' "$case_name" >&2
            return 1
            ;;
    esac
}

prepare_case() {
    if [[ $case_name == ta-ime ]]; then
        block_case "$case_name" "Headless Xorg runner has no active composing IME (e.g., Vietnamese Telex or Japanese) to test candidate window placement and composition commit."
    else
        run_case "$case_name" ta_case
    fi
}
