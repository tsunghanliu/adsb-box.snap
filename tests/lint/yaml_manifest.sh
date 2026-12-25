#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

printf '\n==> Validating YAML files\n'
command -v yamllint >/dev/null 2>&1 || { echo "ERROR: yamllint is not installed" >&2; exit 1; }
yaml_cfg='{extends: relaxed, rules: {line-length: disable, indentation: {indent-sequences: whatever}}}'
yaml_files=("snap/snapcraft.yaml")
if [ -d .github/workflows ]; then
    while IFS= read -r -d '' f; do
        yaml_files+=("$f")
    done < <(find .github/workflows -type f \( -name '*.yml' -o -name '*.yaml' \) -print0 | sort -z)
fi
yamllint -s -d "$yaml_cfg" "${yaml_files[@]}"

printf '\n==> Validating snap/snapcraft.yaml consistency and patches\n'
YAML_PYTHON="python3"
if ! python3 -c "import yaml" >/dev/null 2>&1 && /usr/bin/python3 -c "import yaml" >/dev/null 2>&1; then
    YAML_PYTHON="/usr/bin/python3"
fi
"$YAML_PYTHON" "$REPO_ROOT/tests/lint/check_manifest.py"
