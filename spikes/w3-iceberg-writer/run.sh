#!/bin/sh
# Iceberg writer spike (roadmap W3, ADR-0006): PyIceberg 0.12.0 and DuckDB 2.0.1
# write and read Iceberg tables through the Playground's Polaris on RustFS.
# Usage: spikes/w3-iceberg-writer/run.sh
# Needs docker with compose, curl, gzip, sha256sum and uv on the host; root, tcpdump
# and nsenter for the optional observation of outbound connections. Starts the Playground stack in a
# throwaway Compose project with generated credentials and removes it, its volumes
# and the credentials at the end. Exit 0 only if every check passes.
set -eu

dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
compose_dir=$(CDPATH='' cd -- "$dir/../../deployments/compose" && pwd)
project="mg-writer-$$"
work=$(mktemp -d)
umask 077
failures=0
writer="$project-writer"
tcpdump_pid=

ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }

export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets"
# Port 9000 may be taken by a running Playground.
export MG_RUSTFS_S3_PORT="${SPIKE_S3_PORT:-19400}"
export SPIKE_CATALOG=writer_spike SPIKE_DIR="$dir" SPIKE_SITE="$work/site" SPIKE_EXTENSIONS="$work/extensions"
dc() { "$compose_dir/scripts/compose.sh" --progress quiet -f "$dir/compose.writer.yaml" "$@"; }

cleanup() {
  [ -n "$tcpdump_pid" ] && kill "$tcpdump_pid" 2>/dev/null
  docker rm -f -v "$writer" >/dev/null 2>&1 || true
  docker network rm "$project-egress" >/dev/null 2>&1 || true
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
# A handled signal would otherwise resume the script after cleanup.
trap 'exit 130' INT
trap 'exit 143' TERM

echo "# writer spike project $project"

# 1. Client dependencies, fetched on the host and checked before they are mounted.
#    Python packages: installed from hashes for the container's platform.
if uv pip install -q --target "$SPIKE_SITE" --python-platform x86_64-manylinux_2_28 --python-version 3.13 \
  --require-hashes --only-binary :all: --no-deps -r "$dir/requirements.txt"; then
  ok "Python packages installed from hashes ($(du -sh "$SPIKE_SITE" | cut -f1))"
else
  not_ok "Python packages installed from hashes"
  exit 1
fi
#    DuckDB extensions: downloaded once, checked against duckdb-extensions.sha256.
#    DuckDB also checks each extension's signature when it loads it.
ext="$SPIKE_EXTENSIONS/v2.0.1/linux_amd64"
mkdir -p "$ext"
for name in iceberg httpfs avro; do
  curl -fsS "https://extensions.duckdb.org/v2.0.1/linux_amd64/$name.duckdb_extension.gz" | gzip -dc >"$ext/$name.duckdb_extension"
done
if (cd "$SPIKE_EXTENSIONS" && sha256sum --quiet -c "$dir/duckdb-extensions.sha256"); then
  ok "DuckDB extensions match the recorded SHA-256 checksums"
else
  not_ok "DuckDB extensions match the recorded SHA-256 checksums"
  exit 1
fi
# The writer runs as uid 10010; the mounted files are read-only for it.
chmod -R a+rX "$SPIKE_SITE" "$SPIKE_EXTENSIONS"
chmod a+x "$work"
#    Second layer: DuckDB refuses an extension whose signature does not verify.
#    Control: a copy of avro with one byte flipped.
mkdir -p "$work/tampered/v2.0.1/linux_amd64"
cp "$ext/avro.duckdb_extension" "$work/tampered/v2.0.1/linux_amd64/"
python3 -I - "$work/tampered/v2.0.1/linux_amd64/avro.duckdb_extension" <<'PY'
import sys
data = bytearray(open(sys.argv[1], "rb").read())
data[len(data) // 2] ^= 0xFF
open(sys.argv[1], "wb").write(data)
PY
chmod -R a+rX "$work/tampered"
image=$(sed -n 's/^ *image: //p' "$dir/compose.writer.yaml")
# load_avro EXTENSION_DIR: prints "loaded" or DuckDB's error.
load_avro() {
  docker run --rm --network none --user 10010:10010 -v "$SPIKE_SITE:/opt/spike/site:ro" -v "$1:/x:ro" "$image" python -I -c '
import sys
sys.path.insert(0, "/opt/spike/site")
import duckdb
con = duckdb.connect(config={"extension_directory": "/x", "autoinstall_known_extensions": False, "autoload_known_extensions": False})
try:
    con.execute("LOAD avro")
    print("loaded")
except duckdb.Error as error:
    print(error)
'
}
loaded=$(load_avro "$SPIKE_EXTENSIONS")
tampered=$(load_avro "$work/tampered")
if [ "$loaded" = loaded ] && printf '%s' "$tampered" | grep -q 'signature is either missing or invalid'; then
  ok "DuckDB loads the checked extension and refuses a tampered copy (signature check)"
else
  not_ok "DuckDB loads the checked extension and refuses a tampered copy (got '$loaded' / '$tampered')"
fi

# 2. The Playground stack (PostgreSQL, RustFS, Polaris) with generated secrets.
"$compose_dir/scripts/init-secrets.sh" >/dev/null
start=$(date +%s)
if dc up -d --wait --wait-timeout 180 >"$work/up.log" 2>&1; then
  ok "Playground stack starts and becomes healthy ($(($(date +%s) - start)) s)"
else
  not_ok "Playground stack starts and becomes healthy"
  sed 's/^/#   /' "$work/up.log"
  exit 1
fi

# 3. The writer container on the internal network. It idles until the capture
#    runs, then the checks run in it with docker exec.
dc run -d --no-deps --name "$writer" --entrypoint sleep writer infinity >/dev/null
run_writer() { docker exec "$writer" python -I /opt/spike/writer.py "$@"; }
run_writer offline || failures=$((failures + 1))

# Outbound observation. On the internal network a connection to an outside address
# fails before any packet leaves, so the capture could not see it. For the
# observation the writer also gets a network with a route out, and every packet
# that is not between the writer and the stack is captured.
observe=no
if [ "$(id -u)" = 0 ] && command -v tcpdump >/dev/null && command -v nsenter >/dev/null; then
  docker network create "$project-egress" >/dev/null
  # The writer starts on the internal network; without a gateway priority the
  # new network would not become its default route.
  docker network connect --gw-priority 1 "$project-egress" "$writer"
  subnet=$(docker network inspect -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}' "${project}_internal")
  pid=$(docker inspect -f '{{.State.Pid}}' "$writer")
  # --immediate-mode: packets are handed over at once, not held in the capture
  # buffer, so none are lost when the capture is stopped.
  nsenter -t "$pid" -n tcpdump -i any -n -U --immediate-mode -w "$work/out.pcap" "not (src net $subnet and dst net $subnet)" \
    >"$work/tcpdump.log" 2>&1 &
  tcpdump_pid=$!
  # Wait until the capture is ready.
  i=0
  while ! grep -q 'listening on' "$work/tcpdump.log" && [ $i -lt 50 ]; do
    i=$((i + 1))
    sleep 0.1
  done
  grep -q 'listening on' "$work/tcpdump.log" && observe=yes
fi

run_writer write | tee "$work/writer.out"
# Positive control for the capture: a deliberate connection attempt to 192.0.2.1
# (TEST-NET-1, RFC 5737), which must show up below.
[ "$observe" = yes ] && run_writer probe
[ "$(grep -c '^not ok' "$work/writer.out")" -eq 0 ] || failures=$((failures + $(grep -c '^not ok' "$work/writer.out")))

if [ "$observe" = yes ]; then
  sleep 1
  kill -INT "$tcpdump_pid" 2>/dev/null || true
  wait "$tcpdump_pid" 2>/dev/null || true
  tcpdump_pid=
  # Names looked up (any query type), without the trailing dot. Docker's embedded
  # resolver (127.0.0.11) is reached through a NAT-ed port, so its packets are
  # decoded as DNS explicitly.
  {
    tcpdump -n -r "$work/out.pcap" -T domain 'udp and dst host 127.0.0.11' 2>/dev/null
    tcpdump -n -r "$work/out.pcap" 'dst port 53 and not dst host 127.0.0.11' 2>/dev/null
  } | sed -n 's/.* [0-9]*[+%]* [A-Z][A-Z0-9]*? \([^ ]*\)\. .*/\1/p' | sort -u >"$work/names.txt"
  # Destinations of outbound attempts (TCP SYN or UDP) other than loopback.
  tcpdump -n -r "$work/out.pcap" 'tcp[tcpflags] & tcp-syn != 0 and tcp[tcpflags] & tcp-ack == 0 or udp' 2>/dev/null |
    awk '{ for (i = 1; i <= NF; i++) if ($i == ">") { d = $(i + 1); sub(/:$/, "", d); sub(/\.[0-9]+$/, "", d); if (d !~ /^127\./) print d } }' |
    sort -u >"$work/destinations.txt"
  echo "# DNS names looked up: $(tr '\n' ' ' <"$work/names.txt")"
  echo "# outbound destinations outside the stack: $(tr '\n' ' ' <"$work/destinations.txt")"
  # The capture must have seen the lookups of the two services and the control
  # connection; otherwise "nothing else" would mean nothing.
  if grep -qx polaris "$work/names.txt" && grep -qx rustfs "$work/names.txt" && grep -qx 192.0.2.1 "$work/destinations.txt"; then
    ok "capture saw the lookups of polaris and rustfs and the control connection to 192.0.2.1"
  else
    not_ok "capture saw the lookups of polaris and rustfs and the control connection to 192.0.2.1"
  fi
  others=$(grep -vx 'polaris\|rustfs' "$work/names.txt" | tr '\n' ' ' || true)
  if [ -z "$others" ]; then ok "writers looked up no other names"; else not_ok "writers looked up other names: $others"; fi
  others=$(grep -vx '192\.0\.2\.1' "$work/destinations.txt" | tr '\n' ' ' || true)
  if [ -z "$others" ]; then ok "writers made no other outbound connection attempts"; else not_ok "writers tried to reach: $others"; fi
else
  echo "# outbound observation skipped (needs root, tcpdump and nsenter)"
fi

# 4. No secret value in the writer's output or the stack's logs.
dc logs --no-color >"$work/stack.log" 2>&1
leaks=0
for name in MG_POLARIS_ROOT_SECRET MG_RUSTFS_ACCESS_KEY MG_RUSTFS_SECRET_KEY MG_POSTGRES_PASSWORD MG_POLARIS_DB_PASSWORD; do
  value=$(sed -n "s/^$name=//p" "$MG_COMPOSE_SECRETS_DIR/compose.env")
  if grep -aqF "$value" "$work/writer.out" "$work/stack.log"; then leaks=$((leaks + 1)); fi
done
if [ "$leaks" -eq 0 ]; then ok "no secret value in the writer's output or the stack's logs"; else not_ok "$leaks secret value(s) in output or logs"; fi

# 5. Persistence: stop and start the stack (volumes kept); the tables are still there.
docker rm -f -v "$writer" >/dev/null
dc down >/dev/null 2>&1
if dc up -d --wait --wait-timeout 180 >"$work/up2.log" 2>&1; then
  ok "stack restarts with its volumes"
  dc run --rm --no-deps writer verify || failures=$((failures + 1))
else
  not_ok "stack restarts with its volumes"
  sed 's/^/#   /' "$work/up2.log"
fi

# 6. Footprint and licenses of the client packages (input for ADR-0006).
echo "# all Python packages: $(du -sm "$SPIKE_SITE" | cut -f1) MB; DuckDB extensions: $(du -sm "$SPIKE_EXTENSIONS" | cut -f1) MB"
echo "# packages (name|version|license|installed size):"
dc run --rm --no-deps writer licenses | sed 's/^/#   /'

if [ "$failures" -eq 0 ]; then echo "# all checks passed"; else echo "# $failures check(s) failed"; exit 1; fi
