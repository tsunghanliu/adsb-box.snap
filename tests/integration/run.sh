#!/usr/bin/env bash
set -euo pipefail

# End-to-end snap integration test using Linux vhci-hcd virtual RTL-SDR dongles.
# Usage: sudo tests/integration/run.sh /path/to/adsb-box_*.snap
[ $# -ge 1 ] || { echo "Usage: $0 <path-to-snap-file>" >&2; exit 1; }
SNAP_FILE="$(realpath "$1")"
[ -f "$SNAP_FILE" ] || { echo "ERROR: snap file not found: $SNAP_FILE" >&2; exit 1; }
INTEGRATION_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$INTEGRATION_DIR/../.." && pwd)"
WORKDIR="$(mktemp -d)"
export REPO_ROOT WORKDIR
HOSTS_BACKUP="$WORKDIR/hosts.bak"
VRTLSDR_PID=""
MOCK_FEEDERS_PID=""
# shellcheck source=tests/integration/common.sh
. "$INTEGRATION_DIR/common.sh"

cleanup() {
    local rc=$?
    [ "$rc" -eq 0 ] || dump_diagnostics "$WORKDIR"
    [ -z "$MOCK_FEEDERS_PID" ] || { kill "$MOCK_FEEDERS_PID" 2>/dev/null || true; wait "$MOCK_FEEDERS_PID" 2>/dev/null || true; }
    snap stop adsb-box 2>/dev/null || true
    [ -z "$VRTLSDR_PID" ] || { kill "$VRTLSDR_PID" 2>/dev/null || true; wait "$VRTLSDR_PID" 2>/dev/null || true; }
    [ -f "$HOSTS_BACKUP" ] && cp "$HOSTS_BACKUP" /etc/hosts || true
    rm -rf "$WORKDIR"
    exit "$rc"
}
trap cleanup EXIT

section "Setting up Linux vhci-hcd virtual USB RTL-SDR devices"
if ! modinfo -n vhci-hcd >/dev/null 2>&1; then
    apt-get update -qq
    apt-get install -y -qq "linux-modules-extra-$(uname -r)"
fi
cat > /etc/modprobe.d/blacklist-rtl-sdr-ci.conf <<'EOF'
blacklist dvb_usb_rtl28xxu
blacklist e4000
blacklist rtl2832
EOF
modprobe -r dvb_usb_rtl28xxu 2>/dev/null || true
modprobe vhci-hcd

python3 "$REPO_ROOT/tests/sim/virtual_rtlsdr.py" \
    --device 1090:10900001 --device 978:09780001 --ready-file "$WORKDIR/vrtlsdr.ready" \
    >"$WORKDIR/vrtlsdr.log" 2>&1 &
VRTLSDR_PID=$!
wait_for "virtual RTL-SDR devices ready" 15 test -f "$WORKDIR/vrtlsdr.ready"
check_lsusb() { [ "$(lsusb | grep -c '0bda:2838')" -ge 2 ]; }
wait_for "two 0bda:2838 USB devices in lsusb" 15 check_lsusb
lsusb | grep '0bda:2838'

section "Isolating feeder domains via /etc/hosts and starting local mocks"
cp /etc/hosts "$HOSTS_BACKUP"
cat >> /etc/hosts <<'EOF'
127.0.0.1 feed.adsbexchange.com collector.opensky-network.org feed.flightradar24.com
127.0.0.1 piaware.flightaware.com client.planefinder.net data.planefinder.net
127.0.0.1 mf.radarbox24.com api.radarbox24.com mlat1.rb24.com
EOF
python3 "$INTEGRATION_DIR/mock_feeders.py" --status-file "$WORKDIR/mock_feeders.json" \
    --icao 899001 --adsbx-beast-port 39005 --adsbx-mlat-port 31090 --opensky-port 10004 \
    >"$WORKDIR/mock_feeders.log" 2>&1 &
MOCK_FEEDERS_PID=$!
wait_for "mock feeder status file" 10 test -f "$WORKDIR/mock_feeders.json"

section "Installing adsb-box snap, connecting interfaces, and running rtltest"
snap install --dangerous "$SNAP_FILE"
for plug in raw-usb process-control system-observe network-observe hardware-observe mount-observe; do
    snap connect "adsb-box:$plug"
done
cd /tmp
snap stop adsb-box
rtl_out="$(timeout 5 adsb-box.rtltest -t 2>&1 || true)"
echo "$rtl_out"
printf '%s' "$rtl_out" | grep -q 'Found 2 device(s):'
printf '%s' "$rtl_out" | grep -q '10900001'
printf '%s' "$rtl_out" | grep -q '09780001'
printf '%s' "$rtl_out" | grep -q 'Found Rafael Micro R820T tuner'

section "Configuring receiver, UAT 978, collectd, and isolated feeders"
adsb-box.config set receiver.latitude=25.0330 receiver.longitude=121.5654 receiver.altitude=30 \
    receiver.dump1090.serial=10900001 receiver.dump978.serial=09780001 dump1090.location-accuracy=exact \
    collectd.rrd-cache-timeout=0 adsbexchange.receiverport=39005 adsbexchange.username=ci_test_feeder \
    opensky-network.username=ci_opensky opensky-network.serial=123456789
mkdir -p /var/snap/adsb-box/current/piaware /var/snap/adsb-box/current/fr24feed
touch /var/snap/adsb-box/current/piaware/piaware.conf && chmod 600 /var/snap/adsb-box/current/piaware/piaware.conf
adsb-box.piaware-config uat-receiver-type sdr
adsb-box.piaware-config allow-mlat no
adsb-box.piaware-config adept-serverhosts 127.0.0.1
adsb-box.piaware-config adept-serverport 1200
printf 'receiver="beast-tcp"\nfr24key="0000000000000000"\nhost="127.0.0.1:30005"\nbs="no"\nraw="no"\nlogmode="0"\nmlat="no"\nmlat-without-gps="no"\n' \
    > /var/snap/adsb-box/current/fr24feed/fr24feed.ini
snap start adsb-box

"$INTEGRATION_DIR/check_receivers_web.sh"
"$INTEGRATION_DIR/check_feeders_graphs.sh"
printf '\nALL INTEGRATION TESTS PASSED (%s)\n' "$(dpkg --print-architecture)"
