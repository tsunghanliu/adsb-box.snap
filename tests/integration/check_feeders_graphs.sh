#!/usr/bin/env bash
set -euo pipefail

INTEGRATION_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tests/integration/common.sh
. "$INTEGRATION_DIR/common.sh"

section "Verifying PiAware (faup1090 + faup978 + status.json)"
check_piaware() {
    snap services adsb-box.piaware | grep -q 'active' || return 1
    python3 - <<'PY'
import json, urllib.request
try:
    st = json.loads(urllib.request.urlopen("http://127.0.0.1:8080/status.json", timeout=3).read())
except Exception:
    raise SystemExit(1)
if st.get("radio", {}).get("status") == "green" and st.get("uat_radio", {}).get("status") == "green":
    print(f"PiAware status.json: radio={st['radio']}, uat_radio={st['uat_radio']}")
    raise SystemExit(0)
raise SystemExit(1)
PY
}
wait_for "PiAware status.json radio=green and uat_radio=green" 60 check_piaware
adsb-box.piaware-status || true

section "Verifying Flightradar24 feeder (fr24feed receives dump1090 Beast frames)"
check_fr24() {
    snap services adsb-box.fr24feed | grep -q 'active' || return 1
    python3 - <<'PY'
import json, urllib.request
try:
    m = json.loads(urllib.request.urlopen("http://127.0.0.1:8754/monitor.json", timeout=3).read())
except Exception:
    raise SystemExit(1)
if str(m.get("rx_connected", "0")) == "1" and int(m.get("num_messages", 0) or 0) > 0:
    print(f"fr24feed monitor.json: rx_connected=1, num_messages={m['num_messages']}")
    raise SystemExit(0)
raise SystemExit(1)
PY
}
wait_for "fr24feed rx_connected=1 and num_messages>0" 45 check_fr24
adsb-box.fr24feed-status || true

section "Verifying Plane Finder feeder (pfclient web UI on :30053)"
check_pfclient() {
    snap services adsb-box.pfclient | grep -q 'active' || return 1
    [ "$(curl -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:30053/)" = "200" ]
}
wait_for "pfclient active and serving HTTP 200 on :30053" 30 check_pfclient

section "Verifying OpenSky Network feeder (openskyd config + local mock collector)"
grep -q 'Latitude=25.0330' /var/snap/adsb-box/current/openskyd/conf.d/10-debconf.conf
grep -q 'Username=ci_opensky' /var/snap/adsb-box/current/openskyd/conf.d/10-debconf.conf
check_opensky() {
    snap services adsb-box.openskyd | grep -q 'active' || return 1
    python3 -c 'import json,sys; ep=json.load(open(sys.argv[1])).get("opensky",{}); assert ep.get("connections",0)>=1; print("openskyd:",ep)' "$WORKDIR/mock_feeders.json" 2>/dev/null
}
wait_for "openskyd connecting to local mock collector" 45 check_opensky

section "Verifying ADS-B Exchange feeders (netcat Beast forwarding + mlat-client)"
check_adsbx() {
    python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d.get("adsbx_beast",{}).get("saw_icao") and d.get("adsbx_mlat",{}).get("connections",0)>=1; print("adsbx:",d)' "$WORKDIR/mock_feeders.json" 2>/dev/null
}
wait_for "ADS-B Exchange netcat Beast ICAO 899001 & mlat connection" 60 check_adsbx

section "Verifying RadarBox feeder (rbfeeder on arm64/armhf)"
ARCH="$(dpkg --print-architecture)"
if [ "$ARCH" = "arm64" ] || [ "$ARCH" = "armhf" ]; then
    check_rbfeeder() {
        snap services adsb-box.rbfeeder | grep -q 'active' || return 1
        grep -q 'dump978_enabled=true' /var/snap/adsb-box/current/rbfeeder/rbfeeder.ini
    }
    wait_for "rbfeeder active with dump978 config on $ARCH" 30 check_rbfeeder
else
    echo "Skipping active rbfeeder check on $ARCH (upstream binary is ARM-only)."
fi

section "Verifying collectd and graphs-gend generate performance graphs"
snap services adsb-box.collectd | grep -q 'active'
snap services adsb-box.graphs-gend | grep -q 'active'
check_graph_png() {
    curl -fsS "http://127.0.0.1:8080/cgi-bin/graphs-wanted?period=1h&theme=light" >/dev/null || true
    curl -fsS -o "$WORKDIR/aircraft-1h.png" http://127.0.0.1:8080/graphs/dump1090-localhost-aircraft-1h.png 2>/dev/null || return 1
    python3 -c 'import sys; assert open(sys.argv[1],"rb").read(8) == b"\x89PNG\r\n\x1a\n"' "$WORKDIR/aircraft-1h.png"
}
wait_for "collectd RRD + graphs-gend PNG generation" 120 check_graph_png
echo "Verified valid PNG graph: dump1090-localhost-aircraft-1h.png"
