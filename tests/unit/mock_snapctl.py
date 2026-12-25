#!/usr/bin/env python3
"""JSON-backed mock snapctl for offline unit testing."""

import json, os, sys

STATE = os.environ["MOCK_SNAPCTL_STATE"]
RESTARTS = os.environ["MOCK_SNAPCTL_RESTART_LOG"]


def load() -> dict:
    return json.load(open(STATE, encoding="utf-8"))

def save(doc: dict) -> None:
    with open(STATE + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    os.replace(STATE + ".tmp", STATE)


def main() -> int:
    if len(sys.argv) < 2:
        return 1
    cmd, rest = sys.argv[1], sys.argv[2:]

    if cmd == "get":
        as_doc = bool(rest and rest[0] == "-d")
        keys = rest[1:] if as_doc else rest
        doc = load()
        if not as_doc and len(keys) == 1:
            if keys[0] in doc:
                print(doc[keys[0]])
        else:
            out = {k: doc[k] for k in keys if k in doc}
            print(json.dumps(out, indent="\t"))
    elif cmd == "set":
        doc = load()
        for kv in rest:
            if kv.endswith("!") and "=" not in kv:
                doc.pop(kv[:-1], None)
            elif "=" in kv:
                k, v = kv.split("=", 1)
                doc[k] = v
            else:
                return 1
        save(doc)
    elif cmd == "unset":
        doc = load()
        for k in rest:
            doc.pop(k, None)
        save(doc)
    elif cmd == "restart":
        with open(RESTARTS, "a", encoding="utf-8") as fh:
            for svc in rest:
                fh.write(svc + "\n")
    elif cmd != "is-connected":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
