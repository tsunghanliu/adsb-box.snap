#!/usr/bin/env python3
"""Validate snap/snapcraft.yaml app commands and patches/*.patch integrity."""

import os
import re
import sys
import yaml


def main() -> int:
    with open("snap/snapcraft.yaml", "r", encoding="utf-8") as fh:
        raw_yaml = fh.read()
    manifest = yaml.safe_load(raw_yaml)

    errors = []
    if manifest.get("name") != "adsb-box":
        errors.append(f"Unexpected snap name: {manifest.get('name')!r}")

    apps = manifest.get("apps", {})
    if not apps:
        errors.append("No apps defined in snap/snapcraft.yaml")

    external_bin_cmds = {"bin/generate-wisdom"}
    for app_name, app_cfg in apps.items():
        cmd = app_cfg.get("command", "")
        if not cmd:
            errors.append(f"App {app_name!r} has no command")
        elif cmd.startswith("bin/") and cmd not in external_bin_cmds:
            if not os.path.isfile(cmd):
                errors.append(f"App {app_name!r} command {cmd!r} does not exist")
            elif not os.access(cmd, os.X_OK):
                errors.append(f"App {app_name!r} command {cmd!r} is not executable")

    referenced = sorted(set(re.findall(r"PATCHES_DIR/([A-Za-z0-9_.-]+\.patch)", raw_yaml)))
    all_patches = set(referenced) | {f for f in os.listdir("patches") if f.endswith(".patch")}
    for fname in sorted(all_patches):
        path = os.path.join("patches", fname)
        if not os.path.isfile(path):
            errors.append(f"Referenced patch missing: {path}")
            continue
        with open(path, "r", encoding="utf-8") as pfh:
            content = pfh.read()
        if "--- " not in content or "+++ " not in content or "@@" not in content:
            errors.append(f"Patch {path} does not look like a valid unified diff")

    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1

    print(f"Validated {len(apps)} snap apps and {len(referenced)} referenced patches.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
