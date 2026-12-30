# shellcheck shell=bash
# shellcheck disable=SC2154,SC2329
http_check() {
    "$python" "$feature_root/http-client/checks.py" "$@"
}

http_screen() {
    local image=$1 result=$2
    timeout 8s import -window "$yard_window" -resize 200% "$case_dir/$image.png" || return
    if [[ $result == fetch ]]; then
        http_check screen tesseract "$case_dir/$image.png" "$result"
    else
        timeout 8s "$python" "$feature_root/http-client/native-status.py" \
            "$app_pid" "$case_dir/$image-native.json" || return
        http_check screen tesseract "$case_dir/$image.png" "$result" "$case_dir/$image-native.json"
    fi
}

http_fetch() {
    local image=$1 result=$2 host=$3 minimum=$4 point x y
    point=$(wait_until 12 http_screen "$image-button" fetch)
    read -r x y <<< "$point"
    timeout 5s xdotool mousemove --window "$yard_window" "$x" "$y" click 1
    trace http-tour-fetch --message 'fetch finished' --minimum "$minimum" --timeout 40
    case "$result" in
        public|local)
            trace http-request --field caller=http_tour --field method=GET --field "host=$host" \
                --message 'request finished' --event-field status=200 --minimum "$minimum"
            ;;
        redirect)
            trace http-request --field caller=http_tour --field method=GET --field "host=$host" \
                --message 'HTTPS to HTTP redirect refused' --level INFO
            ;;
        invalid)
            trace http-request --field caller=http_tour --field method=GET --field "host=$host" \
                --minimum "$minimum"
            ;;
    esac
    wait_until 12 http_screen "$image" "$result"
}

http_fixtures() {
    http_check origin
    "$python" -m http.server 8000 --bind 127.0.0.1 --directory origin >origin-stdout.log 2>origin.log &
    monitor_pid=$!
    "$python" "$feature_root/http-client/proxy.py" >proxy-stdout.log 2>proxy-stderr.log &
    other_pid=$!
    http_check listen
    kill -0 "$monitor_pid" "$other_pid"
}

http_configured() {
    trace http-configure --field "proxy=http://127.0.0.1:$1" --message configured
}

http_invalid() {
    trace http-configure --field proxy=invalid --level WARN --message 'invalid network.proxy URL' --minimum "$1"
}

http_case() {
    local url warnings home="$case_dir/home"
    unset HTTP_PROXY http_proxy HTTPS_PROXY https_proxy ALL_PROXY all_proxy
    export NO_PROXY='' no_proxy=''
    export YARD_LIFECYCLE="$YARD_LIFECYCLE,http_tour=debug"
    url=$(http_check url "$case_name")
    export "$tour_variable=$url"

    case "$case_name" in
        redirect-refused) http_check probe ;;
        proxy-*|https-proxy-env) http_fixtures ;;
    esac
    case "$case_name" in
        proxy-explicit|proxy-live-change) http_check settings "$home" '"http://127.0.0.1:8080"' ;;
        proxy-invalid) http_check settings "$home" '"not a URL"' ;;
        https-proxy-env) export HTTPS_PROXY=http://127.0.0.1:8080 ;;
    esac
    start_app
    case "$case_name" in
        public-https) http_fetch public public example.com 1 ;;
        redirect-refused) http_fetch redirect redirect httpbin.org 1 ;;
        proxy-explicit|proxy-live-change)
            http_configured 8080
            http_fetch via-8080 local 127.0.0.1 1
            http_check network 8080:GET
            if [[ $case_name == proxy-live-change ]]; then
                http_check settings "$home" '"http://127.0.0.1:8081"'
                http_configured 8081
                http_fetch via-8081 local 127.0.0.1 2
                http_check network 8080:GET 8081:GET
            fi
            ;;
        proxy-invalid)
            http_invalid 1
            http_fetch invalid-string invalid 127.0.0.1 1
            http_check network
            warnings=$(http_check invalid-count "$home")
            http_check settings "$home" '8080'
            http_invalid "$((warnings + 1))"
            http_fetch invalid-number invalid 127.0.0.1 2
            http_check network
            ;;
        https-proxy-env)
            trace http-configure --field proxy=automatic --message configured
            http_fetch via-connect public example.com 1
            http_check network 8080:CONNECT
            ;;
    esac
}

prepare_case() {
    # The report checks privacy across the completed cases, and the workflow
    # step records http-desktop-proxy-tests before the desktop session starts.
    if [[ $case_name != privacy && $case_name != http-desktop-proxy-tests ]]; then
        run_case "$case_name" http_case
    fi
}
