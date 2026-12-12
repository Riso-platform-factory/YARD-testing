#!/usr/bin/env bash
# Run by the lead on macOS, never by the dispatched worker.
set -Eeuo pipefail
: "${YARD_SOURCE:?Set YARD_SOURCE to a read-only YARD checkout at the manifest commit}"
: "${CARGO_TARGET_DIR:?Set CARGO_TARGET_DIR to an external disposable build directory}"
[[ $(uname -s) == Darwin ]]
scripts=$(cd "$(dirname "$0")/../../scripts" && pwd)
python3 "$scripts/sample-checks.py" build "$YARD_SOURCE"
python3 "$scripts/sample-checks.py" shell-tests "$YARD_SOURCE"
python3 "$scripts/sample-macos.py" "$YARD_SOURCE"
