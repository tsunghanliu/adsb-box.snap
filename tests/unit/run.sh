#!/usr/bin/env bash
set -euo pipefail

UNIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for t in "$UNIT_DIR"/test_*.sh; do
    [ -f "$t" ] || continue
    "$t"
done
for t in "$UNIT_DIR"/test_*.py; do
    [ -f "$t" ] || continue
    python3 -m unittest -v "$t"
done
