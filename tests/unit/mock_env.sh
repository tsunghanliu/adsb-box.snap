#!/usr/bin/env bash
# Shared test harness setting up a temporary SNAP environment with mock snapctl.

setup_mock_env() {
    local unit_dir="$1"
    REPO_ROOT="$(cd "$unit_dir/../.." && pwd)"
    TMPDIR_ROOT="$(mktemp -d)"
    trap 'rm -rf "$TMPDIR_ROOT"' EXIT

    MOCK_BIN="$TMPDIR_ROOT/mock-bin"
    export SNAP="$REPO_ROOT"
    export SNAP_NAME="adsb-box"
    export SNAP_DATA="$TMPDIR_ROOT/snap-data"
    export SNAP_COMMON="$TMPDIR_ROOT/snap-common"
    export SNAP_ARCH="amd64"
    export MOCK_SNAPCTL_STATE="$TMPDIR_ROOT/snapctl-state.json"
    export MOCK_SNAPCTL_RESTART_LOG="$TMPDIR_ROOT/restarts.log"

    mkdir -p "$MOCK_BIN" "$SNAP_DATA" "$SNAP_COMMON"
    printf '{}' > "$MOCK_SNAPCTL_STATE"
    : > "$MOCK_SNAPCTL_RESTART_LOG"

    ln -s "$unit_dir/mock_snapctl.py" "$MOCK_BIN/snapctl"
    cat > "$MOCK_BIN/id" <<'EOF'
#!/usr/bin/env bash
if [ "${1:-}" = "-u" ]; then echo 0; else exec /usr/bin/id "$@"; fi
EOF
    chmod +x "$MOCK_BIN/id"
    export PATH="$MOCK_BIN:$PATH"
}

assert_eq() {
    local actual="$1" expected="$2" msg="$3"
    if [ "$actual" != "$expected" ]; then
        printf 'FAIL: %s\n  expected: %s\n  actual:   %s\n' "$msg" "$expected" "$actual" >&2
        exit 1
    fi
}
