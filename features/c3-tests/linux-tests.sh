#!/usr/bin/env bash
# Called in the pinned YARD checkout by the Linux job, using its build cache.
set -Eeuo pipefail
log="$RESULTS/c3-tests.log"
case_dir="$RESULTS/c3-tests"
mkdir -p "$case_dir"
: > "$log"

overall=0
run_step() {
    set +e
    cargo test --locked "$@" 2>&1 | tee -a "$log"
    local pipe_status=("${PIPESTATUS[@]}")
    set -e
    local step_status=${pipe_status[0]}
    if (( step_status == 0 && ${pipe_status[1]:-0} != 0 )); then step_status=${pipe_status[1]}; fi
    if (( overall == 0 && step_status != 0 )); then overall=$step_status; fi
}

run_step -p yard_shell \
    --test document_drafts \
    --test document_drafts_logging \
    --test document_drafts_abort \
    --test frame_timing \
    --test frame_timing_logging \
    --test system_info \
    --test system_info_logging
run_step -p yard_log
run_step -p yard_app --test hang_monitor_logging

if (( overall == 0 )); then
    detail="C3 cargo tests passed. See c3-tests.log."
    printf 'PASS\n%s\n' "$detail" > "$case_dir/result.txt"
else
    detail="C3 cargo tests failed (exit $overall). See c3-tests.log."
    printf 'FAIL\n%s\n' "$detail" > "$case_dir/result.txt"
fi
printf '%s\n' "$detail" > "$case_dir/checks.txt"
exit "$overall"
