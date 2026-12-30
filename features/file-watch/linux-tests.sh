#!/usr/bin/env bash
# Called in the pinned YARD checkout by the Linux job, using its build cache.
set -Eeuo pipefail
mkdir -p "$RESULTS"
cargo test --locked -p yard_shell \
    --test file_watch \
    --test file_watch_native_loss \
    --test file_watch_logging \
    --test file_watch_pool_and_resilience \
    --test file_watch_symlinks \
    --test file_watch_symlink_logging \
    --test file_watch_start_failure_logging \
    2>&1 | tee "$RESULTS/file-watch-tests.log"
