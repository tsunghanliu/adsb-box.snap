#!/usr/bin/env bash
# Shared helper functions for end-to-end snap integration tests.

section() {
    printf '\n==> %s\n' "$1"
}

wait_for() {
    local desc="$1" timeout_s="$2"
    shift 2
    local deadline=$((SECONDS + timeout_s))
    while [ "$SECONDS" -lt "$deadline" ]; do
        if "$@"; then
            return 0
        fi
        sleep 2
    done
    echo "ERROR: timed out after ${timeout_s}s waiting for: $desc" >&2
    return 1
}

dump_diagnostics() {
    local workdir="$1"
    echo "================ DIAGNOSTICS ================" >&2
    snap services adsb-box >&2 || true
    lsusb >&2 || true
    echo "--- vrtlsdr.log ---" >&2
    tail -n 50 "$workdir/vrtlsdr.log" >&2 || true
    echo "--- mock_feeders.json ---" >&2
    cat "$workdir/mock_feeders.json" >&2 || true
    echo "--- snap logs adsb-box ---" >&2
    snap logs -n=100 adsb-box >&2 || true
    echo "=============================================" >&2
}
