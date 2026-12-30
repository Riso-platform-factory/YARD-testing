#!/usr/bin/env bash
# Called in the pinned YARD checkout by the Linux job, using its build cache.
set -Eeuo pipefail
log="$RESULTS/http-desktop-proxy-tests.log"
case_dir="$RESULTS/http-desktop-proxy-tests"
mkdir -p "$case_dir"
set +e
cargo test --locked -p yard_http --features test-support \
    --test gsettings_subprocess --test desktop_proxy --test desktop_source \
    --test desktop_source_logging --test desktop_direct_logging \
    2>&1 | tee "$log"
pipe_status=("${PIPESTATUS[@]}")
set -e
status=${pipe_status[0]}
if (( status == 0 && ${pipe_status[1]:-0} != 0 )); then status=${pipe_status[1]}; fi
if (( status == 0 )); then
    detail="Desktop proxy cargo tests passed. See http-desktop-proxy-tests.log."
    printf 'PASS\n%s\n' "$detail" > "$case_dir/result.txt"
else
    detail="Desktop proxy cargo tests failed (exit $status). See http-desktop-proxy-tests.log."
    printf 'FAIL\n%s\n' "$detail" > "$case_dir/result.txt"
fi
printf '%s\n' "$detail" > "$case_dir/checks.txt"
exit "$status"
