#!/bin/sh
# End-to-end test of the Bronze ingestion (README.md, "Tests"): a throwaway
# Playground stack, the small generator configuration's batches, every batch
# loaded through ingest.py as mg_writer, then the Bronze tables checked as
# mg_reader against the landing files and the generator's ground truth.
#
# Needs on the host: docker with compose, python3 3.11+, and uv or pip.
# With root, tcpdump and nsenter it also captures the ingest container's
# outbound traffic (telemetry check); without them that part is skipped.
# MG_INGEST_SITE reuses an installed package directory (scripts/install-packages.sh).
#
# Prints TAP-style lines; exits 1 if any check fails. Removes the project, its
# volumes, the extra network and all generated files at the end.
set -u
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
compose_dir=$repo/deployments/compose
project="mg-ingest-$$"
work=$(mktemp -d)
ingest="$project-ingest"
failures=0
tcpdump_pid=

export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets" MG_INGESTION_DIR="$dir"
export MG_LANDING_DIR="$work/landing"

dc() { "$compose_dir/scripts/compose.sh" --progress quiet -f "$dir/compose.ingest.yaml" -f "$dir/tests/compose.test.yaml" "$@"; }
ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }

cleanup() {
  [ -n "$tcpdump_pid" ] && kill "$tcpdump_pid" 2>/dev/null
  docker rm -f -v "$ingest" >/dev/null 2>&1 || true
  docker network rm "$project-egress" >/dev/null 2>&1 || true
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT INT TERM

echo "# ingestion test project $project"

# 1. Packages from hashes, and the landing batches from the small configuration.
if [ -n "${MG_INGEST_SITE:-}" ]; then
  export MG_INGEST_SITE
else
  export MG_INGEST_SITE="$work/site"
  if "$dir/scripts/install-packages.sh" "$MG_INGEST_SITE" >"$work/install.log" 2>&1; then
    ok "packages installed from requirements.txt with hashes"
  else
    not_ok "packages installed from requirements.txt with hashes"
    sed 's/^/#   /' "$work/install.log"
    exit 1
  fi
fi
python3 "$repo/demo/generator/generate.py" generate --config "$repo/demo/generator/tests/small.toml" --out "$MG_LANDING_DIR" >/dev/null
chmod -R a+rX "$work"
batches=$(python3 "$dir/ingest.py" batches --landing "$MG_LANDING_DIR" | cut -d' ' -f1)
count=$(echo "$batches" | wc -l)
last=$(echo "$batches" | tail -1)
[ "$count" -ge 3 ] && ok "$count landing batches pass their checks" || not_ok "landing batches pass their checks"

# 2. The Playground stack with generated secrets; wait for the bootstrap job.
"$compose_dir/scripts/init-secrets.sh" >/dev/null
start=$(date +%s)
if dc up -d --wait --wait-timeout 240 >"$work/up.log" 2>&1 &&
  [ "$(docker wait "$project-lakehouse-bootstrap-1")" = 0 ]; then
  ok "Playground stack healthy and bootstrapped ($(($(date +%s) - start)) s)"
else
  not_ok "Playground stack healthy and bootstrapped"
  sed 's/^/#   /' "$work/up.log"
  exit 1
fi

# 3. The ingest container idles; each command runs in it with docker exec, so that
#    the capture below sees all of them.
dc run -d --no-deps --name "$ingest" --entrypoint sleep ingest infinity >/dev/null
run_ingest() { docker exec "$ingest" python -s /opt/morrow-glow/ingestion/ingest.py "$@"; }

observe=no
if [ "$(id -u)" = 0 ] && command -v tcpdump >/dev/null && command -v nsenter >/dev/null; then
  # On the internal network a packet to the outside fails before it leaves, so the
  # container also gets a network with a route out, and everything that is not
  # between it and the stack is captured (as in spikes/w3-iceberg-writer/run.sh).
  docker network create "$project-egress" >/dev/null
  docker network connect --gw-priority 1 "$project-egress" "$ingest"
  subnet=$(docker network inspect -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}' "${project}_internal")
  pid=$(docker inspect -f '{{.State.Pid}}' "$ingest")
  nsenter -t "$pid" -n tcpdump -i any -n -U --immediate-mode -w "$work/out.pcap" \
    "not (src net $subnet and dst net $subnet)" >"$work/tcpdump.log" 2>&1 &
  tcpdump_pid=$!
  i=0
  while ! grep -q 'listening on' "$work/tcpdump.log" && [ $i -lt 50 ]; do i=$((i + 1)); sleep 0.1; done
  grep -q 'listening on' "$work/tcpdump.log" && observe=yes
fi

# 4. Load every batch but the last, once each.
loaded=0
for batch in $batches; do
  [ "$batch" = "$last" ] && continue
  if run_ingest load --batch "$batch" >"$work/load-$batch.out" 2>&1; then loaded=$((loaded + 1)); fi
done
[ "$loaded" -eq $((count - 1)) ] && ok "batches 1 to $((count - 1)) loaded" || not_ok "only $loaded of $((count - 1)) batches loaded"
telemetry_off=yes
for f in "$work"/load-*.out; do
  python3 -c 'import json,sys; t=json.load(open(sys.argv[1]))["telemetry"]; sys.exit(0 if t == {"dlthub_telemetry": False, "anonymous_tracker_active": False} else 1)' "$f" 2>/dev/null ||
    telemetry_off=no
done
[ "$telemetry_off" = yes ] && ok "dlt telemetry setting false and anonymous tracker inactive in every load" ||
  not_ok "dlt telemetry setting false and anonymous tracker inactive in every load"
json_simple=yes
for f in "$work"/load-*.out; do
  python3 -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1]))["json_library"] == "dlt.common.json._simplejson" else 1)' "$f" 2>/dev/null ||
    json_simple=no
done
[ "$json_simple" = yes ] && ok "dlt serializes with simplejson in every load" || not_ok "dlt serializes with simplejson in every load"
if docker exec "$ingest" python -c 'import orjson' >/dev/null 2>&1; then not_ok "orjson is not installed"; else ok "orjson is not installed"; fi

# 5. Refusals before the last batch: if either loaded anything, the exactly-once
#    checks below would fail.
#    a) A landing file changed after its manifest was written.
cp -a "$MG_LANDING_DIR" "$work/tampered"
sed -i '1s/"USD"/"usd"/' "$work/tampered/orders/$last.jsonl"
MG_LANDING_DIR="$work/tampered" dc run --rm --no-deps ingest load --batch "$last" >"$work/tampered.out" 2>&1
rc=$?
if [ "$rc" = 1 ] && grep -q 'SHA-256 differs' "$work/tampered.out"; then
  ok "a tampered batch file is refused (exit 1) before anything is loaded"
else
  not_ok "a tampered batch file is refused (exit $rc)"
  sed 's/^/#   /' "$work/tampered.out"
fi
#    b) A wrong catalog secret: the catalog refuses the principal; no secret in the output.
docker exec "$ingest" sh -c 'mkdir -p /tmp/bad && cp /run/secrets/rustfs_access_key /run/secrets/rustfs_secret_key /tmp/bad/ &&
  printf wrong-secret > /tmp/bad/polaris_writer_secret' >/dev/null
docker exec -e MG_SECRETS_DIR=/tmp/bad "$ingest" python -s /opt/morrow-glow/ingestion/ingest.py load --batch "$last" \
  >"$work/wrong-secret.out" 2>&1
rc=$?
[ "$rc" = 2 ] && ok "a wrong catalog secret stops the load (exit 2)" || not_ok "a wrong catalog secret stops the load (exit $rc)"

# 6. The last batch, then a positive control for the capture: a connection attempt
#    to 192.0.2.1 (TEST-NET-1, RFC 5737) that must show up.
run_ingest load --batch "$last" >"$work/load-$last.out" 2>&1 && ok "last batch loaded" || not_ok "last batch loaded"
if [ "$observe" = yes ]; then
  docker exec "$ingest" python -c 'import socket; s = socket.socket(); s.settimeout(2); s.connect_ex(("192.0.2.1", 443))' || true
  sleep 1
  kill -INT "$tcpdump_pid" 2>/dev/null || true
  wait "$tcpdump_pid" 2>/dev/null || true
  tcpdump_pid=
  {
    tcpdump -n -r "$work/out.pcap" -T domain 'udp and dst host 127.0.0.11' 2>/dev/null
    tcpdump -n -r "$work/out.pcap" 'dst port 53 and not dst host 127.0.0.11' 2>/dev/null
  } | sed -n 's/.* [0-9]*[+%]* [A-Z][A-Z0-9]*? \([^ ]*\)\. .*/\1/p' | sort -u >"$work/names.txt"
  tcpdump -n -r "$work/out.pcap" 'tcp[tcpflags] & tcp-syn != 0 and tcp[tcpflags] & tcp-ack == 0 or udp' 2>/dev/null |
    awk '{ for (i = 1; i <= NF; i++) if ($i == ">") { d = $(i + 1); sub(/:$/, "", d); sub(/\.[0-9]+$/, "", d); if (d !~ /^127\./) print d } }' |
    sort -u >"$work/destinations.txt"
  echo "# DNS names looked up: $(tr '\n' ' ' <"$work/names.txt")"
  echo "# outbound destinations outside the stack: $(tr '\n' ' ' <"$work/destinations.txt")"
  if grep -qx polaris "$work/names.txt" && grep -qx rustfs "$work/names.txt" && grep -qx 192.0.2.1 "$work/destinations.txt"; then
    ok "capture saw the lookups of polaris and rustfs and the control connection"
  else
    not_ok "capture saw the lookups of polaris and rustfs and the control connection"
  fi
  others=$(grep -vx 'polaris\|rustfs' "$work/names.txt" | tr '\n' ' ' || true)
  [ -z "$others" ] && ok "ingestion looked up no other names (no telemetry)" || not_ok "ingestion looked up other names: $others"
  others=$(grep -vx '192\.0\.2\.1' "$work/destinations.txt" | tr '\n' ' ' || true)
  [ -z "$others" ] && ok "ingestion made no other outbound connection attempts" || not_ok "ingestion tried to reach: $others"
else
  echo "# outbound observation skipped (needs root, tcpdump and nsenter)"
fi

# 7. Bronze as mg_reader: exactly once, equal to the source lines, ground truth.
dc run --rm --no-deps bronze-check | tee "$work/check.out"
grep -q '^ok' "$work/check.out" || not_ok "Bronze check ran"
failures=$((failures + $(grep -c '^not ok' "$work/check.out")))

# 8. No secret value in any output or in the stack's logs.
dc logs --no-color >"$work/stack.log" 2>&1
leaks=0
for name in MG_POLARIS_WRITER_SECRET MG_POLARIS_READER_SECRET MG_POLARIS_ROOT_SECRET MG_RUSTFS_ACCESS_KEY MG_RUSTFS_SECRET_KEY \
  MG_POSTGRES_PASSWORD MG_POLARIS_DB_PASSWORD; do
  value=$(sed -n "s/^$name=//p" "$MG_COMPOSE_SECRETS_DIR/compose.env")
  [ -n "$value" ] || continue
  if grep -aqF "$value" "$work"/*.out "$work/stack.log"; then leaks=$((leaks + 1)); fi
done
[ "$leaks" -eq 0 ] && ok "no secret value in the ingestion output or the stack's logs" || not_ok "$leaks secret value(s) in output or logs"

echo "# $failures failure(s)"
[ "$failures" -eq 0 ]
