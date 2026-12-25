#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

fail=0
err() { printf 'ERROR: %s\n' "$1" >&2; fail=1; }

printf '\n==> Checking executable permissions and shebangs\n'
for f in bin/* snap/hooks/*; do
    [ -f "$f" ] || continue
    [ -x "$f" ] || err "$f is not executable (missing chmod +x)"
    case "$(head -n 1 "$f")" in
        '#!'*) ;;
        *) err "$f is missing a #! shebang" ;;
    esac
done

printf '\n==> Checking shell script syntax\n'
shell_files=()
while IFS= read -r -d '' f; do
    shell_files+=("$f")
done < <(find bin snap/hooks tests -maxdepth 3 -type f \
    \( -path 'bin/*' -o -path 'snap/hooks/*' -o -name '*.sh' \) -print0 | sort -z)
shell_files+=("check-feeder-version.sh")

for f in "${shell_files[@]}"; do
    if head -n 1 "$f" | grep -q 'bash'; then
        bash -n "$f" || err "bash -n failed: $f"
    else
        sh -n "$f" || err "sh -n failed: $f"
    fi
done
sh -n etc/dump1090-fa/config-template || err "sh -n failed: etc/dump1090-fa/config-template"
echo "Checked ${#shell_files[@]} shell scripts + config-template."

printf '\n==> Running ShellCheck\n'
command -v shellcheck >/dev/null 2>&1 || { err "shellcheck is not installed"; exit 1; }
shellcheck -S error "${shell_files[@]}" || err "ShellCheck reported errors"

test_sh=()
while IFS= read -r -d '' f; do
    test_sh+=("$f")
done < <(find tests -type f -name '*.sh' -print0 | sort -z)
if [ "${#test_sh[@]}" -gt 0 ]; then
    shellcheck -S warning "${test_sh[@]}" || err "ShellCheck reported warnings in tests/"
fi

[ "$fail" -eq 0 ]
