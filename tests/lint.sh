#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

for check in "$REPO_ROOT"/tests/lint/*.sh; do
    [ -f "$check" ] || continue
    "$check"
done

printf '\nAll lint and syntax checks PASSED.\n'
