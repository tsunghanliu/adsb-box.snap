#!/usr/bin/env bash
set -euo pipefail

UNIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tests/unit/mock_env.sh
. "$UNIT_DIR/mock_env.sh"
setup_mock_env "$UNIT_DIR"

echo "==> Testing snap hooks (install, post-refresh, configure)"
"$SNAP/snap/hooks/install"
[ -f "$SNAP_COMMON/graphs-mode-migrated" ]

rm -f "$SNAP_COMMON/graphs-mode-migrated"
"$SNAP/snap/hooks/post-refresh"
assert_eq "$(snapctl get graphs.always-generate)" "1" "post-refresh sets graphs.always-generate=1"
[ -f "$SNAP_COMMON/graphs-mode-migrated" ]

snapctl set collectd.rrd-writes-per-seoncd=75 lighttpd.enable-log=1
"$SNAP/snap/hooks/configure"
assert_eq "$(snapctl get collectd.rrd-writes-per-second)" "75" "configure migrates collectd key"
assert_eq "$(snapctl get collectd.rrd-writes-per-seoncd)" "" "configure unsets old collectd key"
assert_eq "$(snapctl get lighttpd.enable-localhost-log)" "1" "configure migrates lighttpd key"
assert_eq "$(snapctl get lighttpd.enable-log)" "" "configure unsets old lighttpd key"

echo "==> Testing bin/rrd-op backup and restore"
rm -rf /tmp/rrd /tmp/rrd.new /tmp/rrd-op.lock
mkdir -p /tmp/rrd/localhost/dump1090-localhost
printf 'dummy-rrd' > /tmp/rrd/localhost/dump1090-localhost/test.rrd
"$SNAP/bin/rrd-op" backup
[ -f "$SNAP_COMMON/collectd/rrd/localhost/dump1090-localhost/test.rrd" ]
rm -rf /tmp/rrd
"$SNAP/bin/rrd-op" restore
assert_eq "$(cat /tmp/rrd/localhost/dump1090-localhost/test.rrd)" "dummy-rrd" "rrd-op restored test.rrd"
rm -rf /tmp/rrd /tmp/rrd-op.lock
echo "hooks and rrd-op unit tests PASSED."
