# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
cache_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

cache_card_crop() {
    local name=$1 width height
    shift
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$name-window.png" &&
        read -r width height < <(identify -format '%w %h\n' "$case_dir/$name-window.png") &&
        timeout 6s convert "$case_dir/$name-window.png" \
            -crop "${width}x$((height / 4))+0+0" +repage "$case_dir/$name.png" &&
        "$python" "$scripts/results.py" ocr tesseract "$case_dir/$name.png" "$@" --phrase
}

cache_case() {
    local root="$case_dir/home/cache"
    export "$tour_variable=1"
    case "$case_name" in
        cache-inactive) unset "$tour_variable" ;;
        cache-obstructed)
            mkdir -p "$root"
            printf 'cache obstruction\n' > "$root/cache_tour" ;;
        cache-xdg|cache-default-linux)
            export XDG_DATA_HOME="$case_dir/platform-data" XDG_CONFIG_HOME="$case_dir/platform-config"
            mkdir -p "$XDG_DATA_HOME" "$XDG_CONFIG_HOME"
            if [[ $case_name == cache-xdg ]]; then
                export XDG_CACHE_HOME="$case_dir/xdg-cache"
                root="$XDG_CACHE_HOME/yard"
            else
                unset XDG_CACHE_HOME
                root="$HOME/.cache/yard"
                if [[ -e $root || -L $root ]]; then
                    printf 'The Linux runner already has a default YARD cache directory. This case requires a fresh directory.\n'
                    return 77
                fi
            fi ;;
    esac
    if [[ -n $case_home ]]; then yard_platform_home=yes start_app; else start_app; fi
    if [[ $case_name != cache-inactive ]]; then click "Write sample"; fi
    trace paths-resolve --message cache --event-field "path=$root"
    case "$case_name" in
        cache-inactive)
            a11y absent Reveal --pid "$app_pid"
            shot no-card ;;
        cache-obstructed)
            trace cache-dir --field extension=cache_tour --level WARN --message 'was not created'
            a11y absent Reveal --pid "$app_pid"
            wait_until 8 cache_card_crop obstruction 'No cache folder' ;;
        *)
            trace cache-dir --field extension=cache_tour --message ready --event-field "path=$root/cache_tour"
            a11y name Reveal --pid "$app_pid"
            wait_until 8 cache_card_crop cache-card "$root/cache_tour" 'hello.txt written'
            if [[ $case_name == cache-reveal ]]; then
                click Reveal
                trace external-open --field kind=reveal --message 'handed off'
                wait_until 8 cache_card_crop revealed revealed
                shot reveal-desktop
                # The GTK portal can put a modal Open With chooser in front
                # of YARD when the runner has no directory handler.
                local chooser
                chooser=$(xdotool search --onlyvisible --name '^Open With' | sed -n '1p') || chooser=''
                if [[ -n $chooser ]]; then
                    timeout 6s xdotool windowactivate --sync "$chooser"
                    timeout 5s xdotool key --clearmodifiers Escape
                fi
            fi ;;
    esac
    timeout 6s xdotool windowactivate --sync "$yard_window"
    timeout 5s xdotool key --clearmodifiers ctrl+q
    wait_until 15 cache_exited
    wait "$app_pid"
    app_pid=''
    "$python" "$feature_root/cache-dir/checks.py" "$case_name" "${case_home:-$case_dir/home}" "$root/cache_tour"
    if [[ $case_name == cache-default-linux ]]; then
        cp "$root/cache_tour/hello.txt" "$case_dir/hello.txt"
    fi
    if [[ $case_name == cache-reveal ]]; then
        printf 'YARD handed off the folder. The X11 session has no configured file manager to verify a window at that path.\n'
        return 77
    fi
}

prepare_case() {
    local case_home=''
    case "$case_name" in
        cache-platform-macos)
            block_case "$case_name" "The Library/Caches platform location is specific to macOS."
            return ;;
        cache-xdg|cache-default-linux)
            case_home="$RESULTS/$case_name/platform-data/yard" ;;
    esac
    run_case "$case_name" cache_case
    if [[ -n $case_home && -d $case_home/logs ]]; then
        mkdir -p "$RESULTS/$case_name/home"
        cp -R "$case_home/logs" "$RESULTS/$case_name/home/"
    fi
}
