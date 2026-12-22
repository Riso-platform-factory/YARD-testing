#!/usr/bin/env bash
# Called in the pinned YARD checkout by the Linux job, using its build cache.
set -Eeuo pipefail
mkdir -p "$RESULTS"
cargo test --locked -p yard_http --features test-support \
    --test gsettings_subprocess --test desktop_proxy --test desktop_source \
    --test desktop_source_logging --test desktop_direct_logging \
    2>&1 | tee "$RESULTS/http-desktop-proxy-tests.log"
