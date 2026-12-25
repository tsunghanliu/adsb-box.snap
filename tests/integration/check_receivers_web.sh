#!/usr/bin/env bash
set -euo pipefail

INTEGRATION_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tests/integration/common.sh
. "$INTEGRATION_DIR/common.sh"

section "Verifying dump1090 decodes synthetic 1090 MHz ADS-B aircraft via virtual USB"
check_dump1090_json() {
    python3 - <<'PY'
import json, urllib.request
try:
    data = json.loads(urllib.request.urlopen("http://127.0.0.1:8080/dump1090/data/aircraft.json", timeout=3).read())
except Exception:
    raise SystemExit(1)
for ac in data.get("aircraft", []):
    if ac.get("hex", "").lower() == "899001" and (ac.get("flight") or "").strip() == "CI1090" and ac.get("alt_baro") == 35000:
        lat, lon = ac.get("lat"), ac.get("lon")
        if lat is not None and lon is not None and abs(lat - 25.033) < 0.05 and abs(lon - 121.565) < 0.05:
            print(f"dump1090 decoded aircraft: {ac}")
            raise SystemExit(0)
raise SystemExit(1)
PY
}
wait_for "dump1090 aircraft.json with ICAO 899001 (CI1090)" 45 check_dump1090_json

section "Verifying dump1090 Beast output stream on TCP port 30005"
python3 - "$INTEGRATION_DIR" <<'PY'
import socket, sys, time
sys.path.insert(0, sys.argv[1])
from mock_feeders import contains_beast_icao
with socket.create_connection(("127.0.0.1", 30005), timeout=5) as s:
    s.settimeout(5)
    buf, deadline = bytearray(), time.monotonic() + 10
    while time.monotonic() < deadline:
        chunk = s.recv(4096)
        if not chunk:
            break
        buf.extend(chunk)
        if contains_beast_icao(bytes(buf), "899001"):
            print(f"Received valid Beast DF17 frame for ICAO 899001 ({len(buf)} bytes)")
            sys.exit(0)
sys.exit(1)
PY

section "Verifying dump978 and skyaware978 decode 978 MHz UAT via virtual USB + SoapySDR"
check_dump978_raw() {
    python3 - <<'PY'
import socket, sys, time
try:
    with socket.create_connection(("127.0.0.1", 30978), timeout=3) as s:
        s.settimeout(3)
        buf, deadline = b"", time.monotonic() + 5
        while time.monotonic() < deadline:
            chunk = s.recv(4096)
            if not chunk:
                break
            buf += chunk
            if b"-08a12345" in buf:
                print("dump978 raw port 30978 emitted UAT frame for a12345")
                sys.exit(0)
except Exception:
    pass
sys.exit(1)
PY
}
wait_for "dump978 raw stream on TCP port 30978" 45 check_dump978_raw

check_skyaware978_json() {
    python3 - <<'PY'
import json, urllib.request
for url in ("http://127.0.0.1:8080/skyaware978/data/aircraft.json", "http://127.0.0.1:8978/data/aircraft.json"):
    try:
        data = json.loads(urllib.request.urlopen(url, timeout=3).read())
    except Exception:
        raise SystemExit(1)
    if not any(ac.get("hex", "").lower() == "a12345" and abs((ac.get("lat") or 0) - 25.033) < 0.05 for ac in data.get("aircraft", [])):
        raise SystemExit(1)
print("skyaware978 decoded UAT aircraft a12345 on :8080 and :8978")
PY
}
wait_for "skyaware978 aircraft.json with UAT ICAO a12345" 45 check_skyaware978_json

section "Verifying lighttpd web UI, CGI endpoints, and settings auth"
for path in "/" "/graphs.html" "/settings.html" "/dump1090/" "/skyaware978/"; do
    [ "$(curl -sS -o /dev/null -w '%{http_code}' "http://127.0.0.1:8080${path}")" = "200" ]
done
curl -fsS http://127.0.0.1:8080/js/config.js | grep -q 'has_uat=true;'
curl -fsS http://127.0.0.1:8080/cgi-bin/config | python3 -c '
import json, sys; d = json.load(sys.stdin)
vals = {s["key"]: s["value"] for s in d["settings"]}
assert d["ok"] and not d["logged_in"] and vals["opensky-network.username"] == "********", vals
'
printf 'ci-secret-pw\nci-secret-pw\n' | adsb-box.config passwd
[ "$(curl -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/cgi-bin/config-admin)" = "401" ]
curl -fsS -u admin:ci-secret-pw http://127.0.0.1:8080/cgi-bin/config-admin | grep -q '"ci_opensky"'
curl -fsS "http://127.0.0.1:8080/cgi-bin/graphs-wanted?period=1h&theme=light" | grep -q '"ok":true'
