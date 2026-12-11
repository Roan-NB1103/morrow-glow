#!/bin/sh
# Self-test for tools/observe-egress.sh: a negative control that makes no network calls
# must report nothing (exit 0); a positive control that resolves a name, connects to a
# TEST-NET-1 address and to the bridge gateway (the host) and makes an MX query must
# report all four (exit 1); a failing or missing target must exit 2.
#
# Usage: sudo tools/observe-egress-controls.sh
# Exit 0 when both controls behave as expected, 1 otherwise.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
image=${EGRESS_HOLDER_IMAGE:-postgres:18.7-alpine@sha256:160c9d77c84f677c94b26bd4756374f9e5a482a2d225b727776e4d8ad864bf58}
out=$(mktemp)
trap 'rm -f "$out"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
failed=0

check() {  # check DESCRIPTION COMMAND...
  desc=$1; shift
  if "$@"; then echo "ok - $desc"; else echo "not ok - $desc"; failed=1; fi
}

# Negative control: the container only sleeps.
rc=0
"$here/observe-egress.sh" -t 8 -- --entrypoint sleep "$image" 30 >"$out" 2>&1 || rc=$?
check "negative control exits 0 (nothing observed)" test "$rc" -eq 0
# shellcheck disable=SC2329 # called through check
none_after() {  # none_after HEADING: the line after HEADING is "  none"
  awk -v h="$1" '$0 == h { getline; found = ($0 == "  none") } END { exit !found }' "$out"
}
check "negative control lists no DNS names" none_after "DNS names queried:"
check "negative control lists no outbound attempts" none_after "Outbound connection attempts (count destination):"
[ "$failed" -eq 0 ] || sed 's/^/# /' "$out"

# Positive control: one DNS lookup, one TCP attempt to 192.0.2.10:443 (RFC 5737, never
# routed) and one to the gateway on port 9 (discard).
rc=0
# shellcheck disable=SC2016 # the script runs inside the container
"$here/observe-egress.sh" -t 12 -- --entrypoint sh "$image" -c '
  gw=$(ip route | awk "/default/ {print \$3}")
  wget -q -T 3 -O /dev/null http://example.org/ 2>/dev/null
  nc -w 2 192.0.2.10 443 </dev/null
  nc -w 1 "$gw" 9 </dev/null
  nslookup -type=mx mx-probe.example.org >/dev/null 2>&1
  sleep 30' >"$out" 2>&1 || rc=$?
check "positive control exits 1 (something observed)" test "$rc" -eq 1
check "positive control reports the DNS name" grep -q '^  example\.org\.$' "$out"
check "positive control reports the TEST-NET-1 connection" grep -qE ' 192\.0\.2\.10:443$' "$out"
check "positive control reports the connection to the host gateway" grep -qE ' [0-9.]+\.1:9$' "$out"
check "positive control reports a non-address query type (MX)" grep -q '^  mx-probe\.example\.org\.$' "$out"
[ "$failed" -eq 0 ] || sed 's/^/# /' "$out"

# Failure controls: a target that exits non-zero without network activity, and a target
# that cannot be started, are incomplete observations (exit 2), not "nothing observed".
rc=0
"$here/observe-egress.sh" -t 3 -- --entrypoint false "$image" >"$out" 2>&1 || rc=$?
check "failing target exits 2 (observation incomplete)" test "$rc" -eq 2
rc=0
"$here/observe-egress.sh" -t 3 -- --pull never --entrypoint sleep morrow-glow-no-such-image:0 30 >"$out" 2>&1 || rc=$?
check "target that cannot start exits 2" test "$rc" -eq 2

exit "$failed"
