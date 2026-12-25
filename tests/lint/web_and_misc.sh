#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

printf '\n==> Checking JavaScript syntax\n'
command -v node >/dev/null 2>&1 || { echo "ERROR: node is not installed" >&2; exit 1; }
for js in www/js/graphs.js www/js/theme.js www/test-vars.js; do
    [ -f "$js" ] || continue
    node --check "$js"
done

python3 - <<'PY'
import glob, re, subprocess, sys, tempfile

failed = False
checked = 0
for path in sorted(glob.glob("www/*.html")):
    html = open(path, "r", encoding="utf-8").read()
    for idx, body in enumerate(re.findall(r"<script(?:\s[^>]*)?>(.*?)</script>", html, re.S | re.I)):
        if not body.strip():
            continue
        checked += 1
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8") as tmp:
            tmp.write(body)
            tmp.flush()
            res = subprocess.run(["node", "--check", tmp.name], capture_output=True, text=True)
            if res.returncode != 0:
                print(f"ERROR: Inline script #{idx} in {path}:\n{res.stderr}", file=sys.stderr)
                failed = True
if failed:
    sys.exit(1)
print(f"Checked {checked} inline HTML <script> blocks.")
PY

printf '\n==> Validating XML files\n'
python3 -c 'import xml.etree.ElementTree as ET; ET.parse("etc/fonts/fonts.conf"); print("etc/fonts/fonts.conf OK")'

printf '\n==> Checking Python syntax\n'
py_files=()
while IFS= read -r -d '' f; do
    py_files+=("$f")
done < <(find tests -type f -name '*.py' -print0 2>/dev/null | sort -z)
if [ "${#py_files[@]}" -gt 0 ]; then
    python3 -m py_compile "${py_files[@]}"
    echo "Checked ${#py_files[@]} Python files."
fi
