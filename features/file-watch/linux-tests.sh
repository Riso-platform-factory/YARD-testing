#!/usr/bin/env bash
# Called in the pinned YARD checkout by the Linux job, using its build cache.
set -Eeuo pipefail
log="$RESULTS/file-watch-tests.log"
case_dir="$RESULTS/file-watch-tests"
mkdir -p "$case_dir"
set +e
cargo test --locked -p yard_shell \
    --test file_watch \
    --test file_watch_native_loss \
    --test file_watch_logging \
    --test file_watch_pool_and_resilience \
    --test file_watch_symlinks \
    --test file_watch_symlink_logging \
    --test file_watch_start_failure_logging \
    2>&1 | tee "$log"
pipe_status=("${PIPESTATUS[@]}")
set -e
status=${pipe_status[0]}
if (( status == 0 && ${pipe_status[1]:-0} != 0 )); then status=${pipe_status[1]}; fi
if (( status == 0 )); then
    detail="File-watch cargo tests passed. See file-watch-tests.log."
    printf 'PASS\n%s\n' "$detail" > "$case_dir/result.txt"
else
    detail="File-watch cargo tests failed (exit $status). See file-watch-tests.log."
    printf 'FAIL\n%s\n' "$detail" > "$case_dir/result.txt"
fi
printf '%s\n' "$detail" > "$case_dir/checks.txt"
exit "$status"
