#!/usr/bin/env bash
set -euo pipefail

UNIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=tests/unit/mock_env.sh
. "$UNIT_DIR/mock_env.sh"
setup_mock_env "$UNIT_DIR"

echo "==> Testing bin/config set/get/list/validation/unset"
out="$("$SNAP/bin/config" --json set \
    receiver.latitude=25.0330 receiver.longitude=121.5654 receiver.altitude=30 \
    receiver.dump1090.serial=10900001 receiver.dump978.serial=09780001 \
    opensky-network.username=testuser)"
python3 -c '
import json, sys
d = json.loads(sys.argv[1])
assert d["ok"] is True and "receiver.latitude" in d["changed"], d
assert d["restarted"][-1] == "lighttpd", d
' "$out"

assert_eq "$("$SNAP/bin/config" get receiver.latitude)" "25.0330" "get receiver.latitude"
assert_eq "$("$SNAP/bin/config" get receiver.dump978.serial)" "09780001" "get receiver.dump978.serial"

# Invalid setting must fail atomically without modifying valid sibling key
if "$SNAP/bin/config" --json set receiver.latitude=10.0 receiver.longitude=999 >/dev/null 2>&1; then
    echo "FAIL: invalid longitude should have failed" >&2
    exit 1
fi
assert_eq "$("$SNAP/bin/config" get receiver.latitude)" "25.0330" "atomic rollback"

"$SNAP/bin/config" set receiver.altitude= >/dev/null
assert_eq "$("$SNAP/bin/config" get receiver.altitude)" "" "unset receiver.altitude"

printf 'secret123\nsecret123\n' | "$SNAP/bin/config" passwd >/dev/null
grep -q '^admin:\$6\$' "$SNAP_DATA/lighttpd/htpasswd"

echo "==> Testing bin/settings-cgi masking, auth, and POST"
cgi_get="$(REQUEST_METHOD=GET SCRIPT_NAME=/cgi-bin/config "$SNAP/bin/settings-cgi")"
python3 -c '
import json, sys
hdr, body = sys.argv[1].split("\r\n\r\n", 1)
assert "200 OK" in hdr, hdr
d = json.loads(body)
vals = {s["key"]: s["value"] for s in d["settings"]}
assert d["ok"] and d["password_set"] and not d["logged_in"], d
assert vals["opensky-network.username"] == "********", vals
assert vals["receiver.latitude"] == "25.0330", vals
' "$cgi_get"

cgi_admin="$(REQUEST_METHOD=GET SCRIPT_NAME=/cgi-bin/config-admin REMOTE_USER=admin "$SNAP/bin/settings-cgi")"
python3 -c '
import json, sys
d = json.loads(sys.argv[1].split("\r\n\r\n", 1)[1])
vals = {s["key"]: s["value"] for s in d["settings"]}
assert d["logged_in"] and vals["opensky-network.username"] == "testuser", d
' "$cgi_admin"

cgi_unauth="$(printf 'lighttpd.port=8081' | REQUEST_METHOD=POST SCRIPT_NAME=/cgi-bin/config CONTENT_LENGTH=18 "$SNAP/bin/settings-cgi")"
printf '%s' "$cgi_unauth" | grep -q 'Status: 403 Forbidden'

cgi_post="$(printf 'lighttpd.port=8081' | REQUEST_METHOD=POST SCRIPT_NAME=/cgi-bin/config-admin REMOTE_USER=admin CONTENT_LENGTH=18 "$SNAP/bin/settings-cgi")"
printf '%s' "$cgi_post" | grep -q 'Status: 200 OK'
assert_eq "$("$SNAP/bin/config" get lighttpd.port)" "8081" "POST updated lighttpd.port"

"$SNAP/bin/config" passwd --disable >/dev/null
assert_eq "$(cat "$SNAP_DATA/lighttpd/htpasswd")" "" "htpasswd cleared on --disable"

echo "==> Testing bin/graphs-wanted-cgi"
rm -rf /tmp/graphs-wanted
REQUEST_METHOD=GET QUERY_STRING='period=24h&theme=dark' "$SNAP/bin/graphs-wanted-cgi" | grep -q 'Status: 200 OK'
[ -f /tmp/graphs-wanted/24h-dark ]
REQUEST_METHOD=GET QUERY_STRING='period=999y&theme=dark' "$SNAP/bin/graphs-wanted-cgi" | grep -q 'Status: 400 Bad Request'
REQUEST_METHOD=POST QUERY_STRING='period=1h' "$SNAP/bin/graphs-wanted-cgi" | grep -q 'Status: 405 Method Not Allowed'
rm -rf /tmp/graphs-wanted
echo "config and CGI unit tests PASSED."
