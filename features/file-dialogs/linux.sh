# shellcheck shell=bash
# Called by the desktop frame.
# shellcheck disable=SC2154,SC2329
file_trace() {
    trace file-dialog --field extension=file_dialog_tour --field "kind=$dialog_kind" "$@"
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

file_case() {
    local label dialog_kind=open dialog_title='Open File' tour=$case_name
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

    export "$tour_variable=$tour"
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

    observe_chooser "$dialog_title"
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
                confirm_chooser_overwrite "$dialog_title" Untitled.txt existing.txt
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


prepare_feature() {
    local name
    mkdir -p "$XDG_CONFIG_HOME/gtk-3.0"
    for name in open open-many folders mixed; do
        mkdir -p "$RESULTS/$name/fixtures"
        printf 'file://%s/%s/fixtures YARD test %s\n' "$RESULTS" "$name" "$name"
    done > "$XDG_CONFIG_HOME/gtk-3.0/bookmarks"
}

prepare_case() {
    if [[ $case_name == no-portal ]]; then
        run_case "$case_name" file_case isolated_portal_case
    elif ! has_portal; then
        block_case "$case_name" 'GTK FileChooser portal did not register. See portal.log and portal-gtk.log.'
    else
        run_case "$case_name" file_case
    fi
}
