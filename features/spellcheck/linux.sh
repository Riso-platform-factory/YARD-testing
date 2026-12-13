# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

sc_atspi() {
    timeout 16s "$python" "$feature_root/$slug/linux-atspi.py" "$@" --pid "$app_pid"
}

sc_check() {
    "$python" "$feature_root/$slug/checks.py" "$@"
}

sc_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

sc_close_clean() {
    if [[ -z ${app_pid:-} ]]; then return 0; fi
    timeout 5s xdotool windowactivate --sync "$yard_window" || true
    timeout 5s xdotool key --clearmodifiers alt+F4 || true
    wait_until 15 sc_exited
    wait "$app_pid" || true
    app_pid=''
}

spellcheck_case() {
    local manifest="$feature_root/$slug/feature.json"
    case "$case_name" in
        spellcheck-fields-linux)
            export SPELLCHECK_TOUR=fields
            start_app
            trace spellcheck-tour-init
            card initial Spellcheck

            sc_atspi wait-status --pattern 'Mixed text · en(?:-[A-Za-z0-9]+)?' --timeout 15
            sc_atspi wait-status --pattern 'English · en(?:-[A-Za-z0-9]+)?' --timeout 15
            sc_atspi wait-status --pattern 'Vietnamese · vi(?:-[A-Za-z0-9]+)?' --timeout 15
            sc_atspi wait-status --pattern 'Password · Off' --timeout 10

            trace spellcheck-discover --field backend=linux --message 'spellcheck discovery finished' --level DEBUG
            trace spellcheck-load --field backend=linux --message 'spellcheck dictionary load finished' --level DEBUG --event-field result=available --minimum 2
            trace spellcheck-check --field backend=linux --message 'spellcheck check finished' --level DEBUG --minimum 3

            # Allow the UI thread to receive check marks and paint the wavy underlines.
            sleep 0.3
            shot with-underlines
            sc_atspi crop --name English --role 'entry,text' --inset 2 --out "$case_dir/english-underline.png"
            sc_atspi crop --name Vietnamese --role 'entry,text' --inset 2 --out "$case_dir/vietnamese-underline.png"
            sc_atspi crop --name Password --role 'password text,entry,text' --inset 2 --out "$case_dir/password-on.png"

            # Turn Spelling off and crop again to prove warning-coloured underlines disappear cleanly.
            sc_atspi click --name Spelling --not-role heading
            sc_atspi wait-status --pattern 'Mixed text · Off' --timeout 10
            sc_atspi wait-status --pattern 'English · Off' --timeout 10
            sc_atspi wait-status --pattern 'Vietnamese · Off' --timeout 10
            sc_atspi wait-status --pattern 'Password · Off' --timeout 10
            sleep 0.3
            sc_atspi crop --name English --role 'entry,text' --inset 2 --out "$case_dir/english-off.png"
            sc_atspi crop --name Vietnamese --role 'entry,text' --inset 2 --out "$case_dir/vietnamese-off.png"
            sc_atspi crop --name Password --role 'password text,entry,text' --inset 2 --out "$case_dir/password-off.png"
            shot final

            sc_close_clean
            sc_check underline "$case_dir/english-underline.png" "$case_dir/english-off.png" \
                --label English --password-on "$case_dir/password-on.png" --password-off "$case_dir/password-off.png"
            sc_check underline "$case_dir/vietnamese-underline.png" "$case_dir/vietnamese-off.png" --label Vietnamese
            sc_check logs "$case_name" "$case_dir/home" "$manifest"
            ;;

        spellcheck-fields-no-dictionaries-linux)
            local empty_root empty_data_home empty_data_dirs quoted_empty_root
            empty_root=$(mktemp -d "${RUNNER_TEMP:-/tmp}/yard-spellcheck-empty.XXXXXXXX")
            empty_data_home="$empty_root/data-home"
            empty_data_dirs="$empty_root/data-dirs"
            mkdir -p "$empty_data_home" "$empty_data_dirs"
            printf -v quoted_empty_root '%q' "$empty_root"
            # Expand the path now because the EXIT trap runs after this function returns.
            # shellcheck disable=SC2064
            trap "cleanup_case; rm -rf -- $quoted_empty_root" EXIT

            # Keep Vulkan software ICD discovery working when XDG_DATA_DIRS points to an empty folder.
            local icds=()
            shopt -s nullglob
            icds=(/usr/share/vulkan/icd.d/*.json)
            shopt -u nullglob
            if [[ -z ${VK_DRIVER_FILES:-} && -z ${VK_ICD_FILENAMES:-} && ${#icds[@]} -gt 0 ]]; then
                local IFS=:
                export VK_ADD_DRIVER_FILES="${icds[*]}"
            fi

            unset DICPATH
            export XDG_DATA_HOME="$empty_data_home"
            export XDG_DATA_DIRS="$empty_data_dirs"
            export SPELLCHECK_TOUR=fields

            start_app
            trace spellcheck-tour-init
            card initial Spellcheck

            sc_atspi wait-status --pattern 'Mixed text · Unavailable \(dictionary missing\)' --timeout 15
            sc_atspi wait-status --pattern 'English · Unavailable \(dictionary missing\)' --timeout 15
            sc_atspi wait-status --pattern 'Vietnamese · Unavailable \(dictionary missing\)' --timeout 15
            sc_atspi wait-status --pattern 'Password · Off' --timeout 10

            trace spellcheck-discover --field backend=linux --message 'spellcheck unavailable' --level INFO --event-field reason=NoLanguage --minimum 3
            shot final

            sc_close_clean
            sc_check logs "$case_name" "$case_dir/home" "$manifest" \
                --extra-marker "$empty_root" \
                --extra-marker "$empty_data_home" \
                --extra-marker "$empty_data_dirs"
            ;;

        spellcheck-menu-smoke)
            export SPELLCHECK_TOUR=menu
            start_app
            trace spellcheck-tour-init
            card initial Spellcheck

            sc_atspi wait-status --pattern 'en(?:-[A-Za-z0-9]+)?' --timeout 15
            trace spellcheck-discover --field backend=linux --message 'spellcheck discovery finished' --level DEBUG
            trace spellcheck-load --field backend=linux --message 'spellcheck dictionary load finished' --level DEBUG --event-field result=available
            trace spellcheck-check --field backend=linux --message 'spellcheck check finished' --level DEBUG
            sleep 0.25

            # Focus the editor and place the caret inside the first misspelled word ("Chek", 0..4).
            sc_atspi click --name 'Spelling menu' --role 'entry,text'
            sc_atspi wait-focus --name 'Spelling menu' --role 'entry,text'
            timeout 5s xdotool key --clearmodifiers Home
            sleep 0.08
            timeout 5s xdotool key --clearmodifiers Right
            sleep 0.08

            timeout 5s xdotool key --clearmodifiers Shift+F10
            trace menu-open --field id=text-context-menu --field via=keyboard
            trace spellcheck-suggest --field backend=linux --message 'spellcheck suggestions finished' --level DEBUG
            sc_atspi wait-spelling-menu --timeout 8 > "$case_dir/menu.json"
            sleep 0.15
            shot menu-open

            timeout 5s xdotool key --clearmodifiers Escape
            sc_atspi menu-absent --timeout 6
            shot final

            sc_close_clean
            sc_check menu "$case_dir/menu.json"
            sc_check logs "$case_name" "$case_dir/home" "$manifest" --menu-json "$case_dir/menu.json"
            ;;

        *)
            printf 'Unknown spellcheck Linux case: %s\n' "$case_name" >&2
            return 1
            ;;
    esac
}

prepare_case() { run_case "$case_name" spellcheck_case; }
