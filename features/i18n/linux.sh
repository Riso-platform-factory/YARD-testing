# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329

i18n_check() {
    "$python" "$feature_root/i18n/checks.py" "$@"
}

i18n_capture() {
    local image="$case_dir/$1.png"
    local operation=$2
    shift 2
    timeout 8s import -window "$yard_window" -resize 200% "$image" || return
    if [[ $operation == greeting && $2 == en ]]; then
        local crop="${image%.png}-card.png"
        timeout 6s convert "$image" -crop 720x660+0+65 +repage -resize 150% -colorspace gray "$crop" || return
        image=$crop
    fi
    if [[ $operation == line ]]; then
        local width height crop="${image%.png}-message.png"
        read -r width height < <(identify -format '%w %h\n' "$image") || return
        timeout 6s convert "$image" \
            -crop "$((width * 23 / 100))x$((height * 27 / 1000))+$((width * 30 / 100))+$((height * 133 / 1000))" \
            +repage -resize 150% -colorspace gray -auto-level "$crop" || return
        image=$crop
    fi
    if [[ $operation == phrase ]]; then
        local width height alt="${image%.png}-contrast.png"
        read -r width height < <(identify -format '%w %h\n' "$image") || return
        timeout 6s convert "$image" \
            -crop "$((width - width * 18 / 100))x${height}+$((width * 18 / 100))+0" \
            +repage -colorspace gray -gamma 0.5 "$alt" || return
        i18n_check phrase tesseract "$image" "$1" --alt "$alt" "${@:2}"
        return
    fi
    i18n_check "$operation" tesseract "$image" "$@"
}

i18n_caption() {
    local image=$1 expected=$2
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image.png" &&
        "$python" "$scripts/tour-observe.py" "$case_dir/$image.png" "$expected" --pid "$app_pid"
}

i18n_key() {
    timeout 5s xdotool key --clearmodifiers "$@"
}

i18n_trace_mark() {
    local log="$1/logs/lifecycle.jsonl"
    if [[ -f $log ]]; then awk 'END{print NR}' "$log"; else printf '0\n'; fi
}

i18n_locale() {
    local after=${3:-0}
    trace locale-apply --after-line "$after" --field status=matched --field "source=${2:-setting}" --message applied
}

i18n_exited() { ! kill -0 "$app_pid" 2>/dev/null; }

i18n_close_clean() {
    [[ -n ${app_pid:-} ]] || return 0
    timeout 5s xdotool windowactivate --sync "$yard_window"
    i18n_key alt+F4
    wait_until 15 i18n_exited
    wait "$app_pid" || true
    app_pid=''
}

i18n_case() {
    local home="$case_dir/home" initial=en locale mark
    case "$case_name" in
        i18n-english) initial=en-US ;;
        i18n-system) initial="vi" ;;
    esac
    case "$case_name" in
        i18n-english|i18n-system) ;;
        *)
            if ! tesseract --list-langs 2>/dev/null | grep -x vie >/dev/null; then
                printf 'Tesseract Vietnamese language data is unavailable.\n' >&2
                return 77
            fi
            ;;
    esac
    i18n_check seed "$home" "$initial"
    export "$tour_variable=1"
    if [[ $case_name == i18n-system ]]; then export LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8; fi
    start_app
    for locale in en vi; do
        trace catalog-register --field namespace=i18n_tour --field "locale=$locale" --message registered
    done
    if [[ $case_name == i18n-english ]]; then
        mark=$(i18n_trace_mark "$home")
        click 'Change language'
        i18n_locale en setting "$mark"
        wait_until 8 i18n_check verify "$home" en
        wait_until 8 i18n_capture english greeting "$source_dir" en
        i18n_close_clean
        return
    fi
    if [[ $case_name == i18n-system ]]; then
        mark=$(i18n_trace_mark "$home")
        click 'Đổi ngôn ngữ'
        i18n_locale en system "$mark"
        wait_until 8 i18n_check verify "$home" system
        wait_until 10 i18n_caption system 'Language: System (en)'
        mark=$(i18n_trace_mark "$home")
        click 'Change language'
        i18n_locale en setting "$mark"
        wait_until 8 i18n_check verify "$home" en
        wait_until 10 i18n_caption english 'Language: English (en)'
        i18n_close_clean
        return
    fi
    if [[ $case_name == i18n-toast ]]; then
        click 'Show toast'
        a11y name Dismiss --pid "$app_pid"
        printf 'AT-SPI exposed Dismiss in English.\n'
        click Dismiss
    fi
    mark=$(i18n_trace_mark "$home")
    click 'Change language'
    i18n_locale vi setting "$mark"
    wait_until 8 i18n_check verify "$home" vi

    case "$case_name" in
        i18n-vietnamese)
            wait_until 8 i18n_capture vietnamese greeting "$source_dir" vi
            ;;
        i18n-menus-and-palette)
            a11y name 'Tệp' --pid "$app_pid" --role 'menu item'
            a11y name 'Xem' --pid "$app_pid" --role 'menu item'
            i18n_key ctrl+shift+p
            a11y name 'Lệnh' --pid "$app_pid" --placeholder 'Chạy lệnh…'
            shot palette
            local phase query
            for phase in accents reordered action underscore; do
                query=$(i18n_check palette-query "$phase")
                i18n_key ctrl+a
                timeout 5s xdotool type --clearmodifiers --delay 25 "$query"
                timeout 16s "$python" "$feature_root/i18n/palette-linux.py" \
                    "$app_pid" "$query" "$case_dir/palette-$phase"
            done
            i18n_key ctrl+a
            timeout 5s xdotool type --clearmodifiers zzzyardnomatchzzz
            wait_until 8 i18n_capture no-matches line vie 'Không có kết quả'
            i18n_key Escape
            i18n_close_clean
            printf 'The palette and rebuilt Vietnamese menu titles were verified. GPUI stores application menus on Linux and exposes no native application menu to open.\n'
            return 77
            ;;
        i18n-editor)
            i18n_key ctrl+comma
            trace settings-editor-open --message opened
            "$python" "$feature_root/settings-page/linux-a11y.py" "$app_pid" open "$case_dir/settings-open-atspi.json" 'Tìm cài đặt'
            a11y select 'Chung' --pid "$app_pid" --role 'list item'
            wait_until 8 i18n_capture settings-vi phrase vie 'Cài đặt' 'Ngôn ngữ' 'Mã ngôn ngữ'
            a11y select 'Mã ngôn ngữ' --pid "$app_pid" --role 'combo box'
            mark=$(i18n_trace_mark "$home")
            a11y select English --pid "$app_pid" --role 'check menu item'
            trace settings-editor-change --after-line "$mark" --field section=language --field field=locale
            i18n_locale en setting "$mark"
            wait_until 8 i18n_check verify "$home" en
            wait_until 8 i18n_capture settings-en phrase eng Settings Language Locale
            a11y name File --pid "$app_pid" --role 'menu item'
            a11y name View --pid "$app_pid" --role 'menu item'
            i18n_close_clean
            printf 'The open editor and the rebuilt English menu titles were verified. GPUI exposes no native application menu on Linux.\n'
            return 77
            ;;
        i18n-toast)
            click 'Hiện thông báo'
            a11y name 'Bỏ qua' --pid "$app_pid"
            printf 'AT-SPI exposed Bỏ qua in Vietnamese.\n'
            trace toast-show --message 'timer started' --minimum 2
            wait_until 6 i18n_capture toast screen vie 'Thông báo từ bản thử ngôn ngữ'
            ;;
    esac
    i18n_close_clean
}

prepare_case() {
    run_case "$case_name" i18n_case
}
