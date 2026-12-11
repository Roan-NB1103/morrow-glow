#!/bin/sh
# W6 dbt version check (ROADMAP_16_WEEKS.md, week 6, first item): dbt-oss
# 2.0.15 (dbt v2, Apache-2.0) with DuckDB 2.0.1 writes Iceberg tables through
# the Playground's Polaris catalog, without downloading anything at run time
# and with dbt's telemetry switched off. Throwaway experiment, not product code.
#
# Usage: spikes/w6-dbt-version/run.sh
# Needs Docker with Compose, uv, curl and sha256sum. With root, tcpdump and
# nsenter it also records the dbt container's DNS lookups and outbound
# connections, and measures the telemetry switches.
# SPIKE_PLATFORM=linux/arm64 SPIKE_IMAGE=<arm64 image with python3>
# SPIKE_PYTHON_VERSION=<its Python version> runs the dbt client on arm64 (for
# example under QEMU emulation); Polaris and RustFS keep the host's platform.
set -eu

dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
compose_dir=$(CDPATH='' cd -- "$dir/../../deployments/compose" && pwd)
project="mg-dbt-$$"
probe="$project-probe"
work=$(mktemp -d)
umask 077
failures=0
tcpdump_pid=

ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }
show() { sed 's/^/#   /' "$@"; }

platform=${SPIKE_PLATFORM:-}
case "${platform:-linux/$(uname -m)}" in
  linux/x86_64 | linux/amd64) arch=amd64 machine=x86_64 ;;
  linux/aarch64 | linux/arm64) arch=arm64 machine=aarch64 ;;
  *) echo "error: unsupported platform ${platform:-$(uname -m)}" >&2; exit 2 ;;
esac
python_version=${SPIKE_PYTHON_VERSION:-3.13}

export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets"
# The stack publishes RustFS's S3 port on loopback; use one that does not clash.
export MG_RUSTFS_S3_PORT="${SPIKE_S3_PORT:-19700}"
export SPIKE_DIR="$dir" SPIKE_SITE="$work/site" SPIKE_DUCKDB="$work/duckdb" SPIKE_EXTENSIONS="$work/extensions"
files="-f $dir/compose.dbt.yaml"
if [ -n "$platform" ]; then
  : "${SPIKE_IMAGE:?SPIKE_IMAGE is required with SPIKE_PLATFORM}"
  printf 'services:\n  dbt-writer: {platform: "%s", image: "%s"}\n  dbt-reader: {platform: "%s", image: "%s"}\n' \
    "$platform" "$SPIKE_IMAGE" "$platform" "$SPIKE_IMAGE" >"$work/compose.platform.yaml"
  files="$files -f $work/compose.platform.yaml"
fi
# shellcheck disable=SC2086 # $files is a list of arguments
dc() { "$compose_dir/scripts/compose.sh" --progress quiet $files "$@"; }

cleanup() {
  [ -n "$tcpdump_pid" ] && kill "$tcpdump_pid" 2>/dev/null
  docker rm -f "$probe" >/dev/null 2>&1 || true
  dc --profile spike down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "# dbt version check, project $project, dbt client on linux/$arch"

# 1. dbt-oss and its Python packages, from hashes (requirements.txt).
if uv pip install -q --target "$SPIKE_SITE" --python-platform "$machine-manylinux_2_28" --python-version "$python_version" \
  --require-hashes --only-binary :all: --no-deps -r "$dir/requirements.txt"; then
  ok "dbt-oss installed from hashes ($(du -sh "$SPIKE_SITE" | cut -f1))"
else
  not_ok "dbt-oss installed from hashes"
  exit 1
fi

# 2. The DuckDB driver: DuckDB's own shared library from its GitHub release.
tarball="duckdb-shared-libs-linux-$arch.tar.gz"
mkdir -p "$work/download" "$SPIKE_DUCKDB"
curl -fsSL --proto '=https' -o "$work/download/$tarball" "https://github.com/duckdb/duckdb/releases/download/v2.0.1/$tarball"
if (cd "$work/download" && grep " $tarball\$" "$dir/libduckdb.sha256" | sha256sum --quiet -c) &&
  tar -xzf "$work/download/$tarball" -C "$SPIKE_DUCKDB" libduckdb.so; then
  ok "DuckDB 2.0.1 shared library matches the recorded SHA-256 checksum"
else
  not_ok "DuckDB 2.0.1 shared library matches the recorded SHA-256 checksum"
  exit 1
fi

# 3. DuckDB extensions, fetched here and checked; dbt only finds them on disk.
ext="$SPIKE_EXTENSIONS/v2.0.1/linux_$arch"
mkdir -p "$ext"
for name in iceberg httpfs avro; do
  curl -fsS --proto '=https' "https://extensions.duckdb.org/v2.0.1/linux_$arch/$name.duckdb_extension.gz" |
    gzip -dc >"$ext/$name.duckdb_extension"
done
if (cd "$SPIKE_EXTENSIONS" && grep "linux_$arch/" "$dir/duckdb-extensions.sha256" | sha256sum --quiet -c); then
  ok "DuckDB extensions match the recorded SHA-256 checksums"
else
  not_ok "DuckDB extensions match the recorded SHA-256 checksums"
  exit 1
fi
chmod -R a+rX "$SPIKE_SITE" "$SPIKE_DUCKDB" "$SPIKE_EXTENSIONS"
chmod a+x "$work"

# 4. Without the driver manifest and without a network, dbt finds no DuckDB
#    driver and would fetch one from the dbt Labs CDN: the step this spike
#    replaces. Runs before the stack, in a container with no network at all.
image=${SPIKE_IMAGE:-python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7}
docker run --rm --network none ${platform:+--platform "$platform"} --user 10012:10012 \
  -e HOME=/tmp -e PYTHONPATH=/opt/spike/site -e PYTHONDONTWRITEBYTECODE=1 \
  -e DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false -e DO_NOT_TRACK=1 \
  -e MG_POLARIS_CLIENT_ID=unused -e MG_POLARIS_CLIENT_SECRET=unused -e MG_RUSTFS_ACCESS_KEY=unused -e MG_RUSTFS_SECRET_KEY=unused \
  -v "$SPIKE_SITE:/opt/spike/site:ro" -v "$dir/project:/opt/spike/project:ro" \
  --entrypoint sh "$image" -c 'cp -R /opt/spike/project /tmp/p && cd /tmp/p &&
    exec python3 -s -c "import sys; sys.argv[0] = \"dbt\"; from dbt.cli.main import cli; cli()" debug' \
  >"$work/no-driver.out" 2>&1 || true
# shellcheck disable=SC2016 # backquotes are literal text in dbt's message
if grep -q 'Failed to load `duckdb` driver from name, then failed to load it from the CDN' "$work/no-driver.out"; then
  ok "without the manifest, dbt finds no DuckDB driver and tries the dbt Labs CDN (refused offline)"
else
  not_ok "without the manifest, dbt finds no DuckDB driver and tries the dbt Labs CDN"
  show "$work/no-driver.out"
fi

# 5. The Playground stack with the catalog bootstrap.
"$compose_dir/scripts/init-secrets.sh" >/dev/null
start=$(date +%s)
if dc up -d --wait --wait-timeout 240 >"$work/up.log" 2>&1 && dc wait lakehouse-bootstrap >>"$work/up.log" 2>&1; then
  ok "Playground stack starts and the lakehouse bootstrap completes ($(($(date +%s) - start)) s)"
else
  not_ok "Playground stack starts and the lakehouse bootstrap completes"
  show "$work/up.log"
  exit 1
fi

# 6. A long-lived writer container: the writer's dbt commands run in it with
#    docker exec, so that its network namespace can be observed throughout.
dc run -d --no-deps --name "$probe" --entrypoint sleep dbt-writer 3600 >/dev/null
writer() { docker exec "$probe" /opt/spike/project/entry.sh "$@"; }
reader() { dc run --rm --no-deps dbt-reader "$@"; }

observe=no
capture() { # file: start recording the probe's traffic outside the stack network
  pid=$(docker inspect -f '{{.State.Pid}}' "$probe")
  subnet=$(docker network inspect "${project}_internal" -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}')
  nsenter -t "$pid" -n tcpdump -i any -n -U --immediate-mode -w "$1" \
    "not (src net $subnet and dst net $subnet)" >"$1.log" 2>&1 &
  tcpdump_pid=$!
  i=0
  while ! grep -q 'listening on' "$1.log" && [ $i -lt 50 ]; do i=$((i + 1)); sleep 0.1; done
  grep -q 'listening on' "$1.log"
}
stop_capture() {
  sleep 2
  kill -INT "$tcpdump_pid" 2>/dev/null || true
  wait "$tcpdump_pid" 2>/dev/null || true
  tcpdump_pid=
}
names() { # pcap: the DNS names looked up through Docker's resolver, one per line
  tcpdump -n -r "$1" -T domain 'udp and dst host 127.0.0.11' 2>/dev/null |
    grep -o -E '(A|AAAA)\? [^ ]+' | sed 's/^.*? //; s/\.$//' | sort -u
}
if [ "$(id -u)" = 0 ] && command -v tcpdump >/dev/null && command -v nsenter >/dev/null; then
  capture "$work/main.pcap" && observe=yes
fi

# 7. The writer builds the models: a table and two incremental models (append
#    and merge), with unique/not_null tests, all in the Polaris catalog.
writer debug >"$work/debug.out" 2>&1 || true
if grep -q 'Debugging connection test: OK' "$work/debug.out"; then
  ok "dbt debug connects: DuckDB driver from the manifest, extensions loaded, catalog attached"
else
  not_ok "dbt debug connects"
  show "$work/debug.out"
fi
writer build --vars '{batch: 1}' >"$work/build1.out" 2>&1 || true
if grep -q 'Summary: 9 total | 9 success' "$work/build1.out"; then
  ok "first build as mg_writer: 3 Iceberg models and 6 tests succeed"
else
  not_ok "first build as mg_writer: 3 Iceberg models and 6 tests succeed"
  show "$work/build1.out"
fi
writer build --vars '{batch: 2}' --select probe_events_append probe_customers_merge >"$work/build2.out" 2>&1 || true
if grep -q 'Summary: 6 total | 6 success' "$work/build2.out"; then
  ok "second build: incremental append and merge models and their tests succeed"
else
  not_ok "second build: incremental append and merge models and their tests succeed"
  show "$work/build2.out"
fi

# 8. A table model cannot be rebuilt: dbt replaces the table by dropping it,
#    and the writer role has no drop privilege. The old table stays.
writer run --select probe_orders >"$work/rerun.out" 2>&1 || true
if grep -q 'not authorized for op DROP_TABLE_WITHOUT_PURGE' "$work/rerun.out"; then
  ok "rebuilding the table model is refused: mg_writer may not drop tables (known limitation)"
else
  not_ok "rebuilding the table model is refused for lack of the drop privilege"
  show "$work/rerun.out"
fi
[ "$observe" = yes ] && stop_capture

# 9. The reader reads the results back and cannot write.
reader show --inline "select 'events=' || string_agg(event_id::varchar || ':' || kind, ',' order by event_id) as v from lake.spike_dbt.probe_events_append union all select 'customers=' || string_agg(customer_id::varchar || ':' || tier, ',' order by customer_id) from lake.spike_dbt.probe_customers_merge union all select 'orders=' || count(*)::varchar from lake.spike_dbt.probe_orders" \
  >"$work/read.out" 2>&1 || true
if grep -q 'events=1:signup,2:login,3:purchase,4:refund' "$work/read.out" &&
  grep -q 'customers=1:bronze,2:gold,3:bronze' "$work/read.out" && grep -q 'orders=3 ' "$work/read.out"; then
  ok "mg_reader reads the results: 4 appended events, merged customers, the table's 3 rows kept"
else
  not_ok "mg_reader reads the expected results"
  show "$work/read.out"
fi
reader run --select probe_customers_merge --vars '{batch: 2}' >"$work/reader-write.out" 2>&1 || true
if grep -q 'Forbidden_403' "$work/reader-write.out" && grep -q 'Summary: 1 total | 1 error' "$work/reader-write.out"; then
  ok "mg_reader cannot write: Polaris refuses its commit (403)"
else
  not_ok "mg_reader cannot write"
  show "$work/reader-write.out"
fi

# 10. Outbound traffic of the writer's runs, and the telemetry switches.
if [ "$observe" = yes ]; then
  names "$work/main.pcap" >"$work/main.names"
  echo "# DNS names looked up by the writer's runs: $(tr '\n' ' ' <"$work/main.names")"
  if [ "$(grep -cvxE 'polaris|rustfs' "$work/main.names")" = 0 ] && grep -qx polaris "$work/main.names"; then
    ok "with telemetry off, dbt looks up only polaris and rustfs: no dbt Labs host, no CDN"
  else
    not_ok "with telemetry off, dbt looks up only polaris and rustfs"
  fi
  if tcpdump -n -r "$work/main.pcap" 'tcp[tcpflags] & tcp-syn != 0 and tcp[tcpflags] & tcp-ack == 0' 2>/dev/null | grep -q .; then
    not_ok "no connection attempt leaves the stack network"
  else
    ok "no connection attempt leaves the stack network"
  fi
  # Each case runs dbt debug with some of the two documented switches unset.
  telemetry() { # name, then env(1) arguments
    case_name=$1
    shift
    capture "$work/$case_name.pcap" || return 1
    docker exec "$probe" env "$@" /opt/spike/project/entry.sh debug >"$work/$case_name.out" 2>&1 || true
    stop_capture
    if names "$work/$case_name.pcap" | grep -qx 'p.vx.dbt.com'; then echo sends; else echo silent; fi
  }
  both_unset=$(telemetry both-unset -u DO_NOT_TRACK -u DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS)
  engine_only=$(telemetry engine-only -u DO_NOT_TRACK)
  dnt_only=$(telemetry dnt-only -u DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS)
  if [ "$both_unset" = sends ]; then
    ok "positive control: with both switches unset, dbt looks up its telemetry host p.vx.dbt.com"
  else
    not_ok "positive control: with both switches unset, dbt looks up p.vx.dbt.com"
  fi
  if [ "$engine_only" = silent ]; then
    ok "DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false alone switches telemetry off"
  else
    not_ok "DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false alone switches telemetry off"
  fi
  # dbt's documentation says DO_NOT_TRACK=1 also works; recorded, not required.
  echo "# finding: with DO_NOT_TRACK=1 alone, dbt-oss 2.0.15 $([ "$dnt_only" = sends ] && echo 'still looks up p.vx.dbt.com' || echo 'stays silent')"
else
  echo "# outbound observation and telemetry measurement skipped (needs root, tcpdump and nsenter)"
fi

# 11. No secret value in the outputs, dbt's logs and artifacts, or the stack's logs.
docker cp -q "$probe:/tmp/project" "$work/dbt-files" 2>/dev/null || true
docker cp -q "$probe:/tmp/.dbt" "$work/dbt-home" 2>/dev/null || true
dc logs --no-color >"$work/stack.log" 2>&1
leaks=0
for name in MG_POSTGRES_PASSWORD MG_RUSTFS_ACCESS_KEY MG_RUSTFS_SECRET_KEY MG_POLARIS_DB_PASSWORD \
  MG_POLARIS_ROOT_SECRET MG_POLARIS_WRITER_SECRET MG_POLARIS_READER_SECRET; do
  value=$(sed -n "s/^$name=//p" "$MG_COMPOSE_SECRETS_DIR/compose.env")
  [ -n "$value" ] || { not_ok "secret $name was generated"; continue; }
  if grep -raqF "$value" "$work"/*.out "$work/stack.log" "$work/dbt-files" "$work/dbt-home" 2>/dev/null; then
    leaks=$((leaks + 1))
  fi
done
if [ "$leaks" -eq 0 ]; then
  ok "no secret value in dbt's output, logs, target/ files or the stack's logs"
else
  not_ok "$leaks secret value(s) in output, logs or files"
fi

echo "# sizes: dbt-oss with packages $(du -sm "$SPIKE_SITE" | cut -f1) MB; DuckDB library $(du -sm "$SPIKE_DUCKDB" | cut -f1) MB; extensions $(du -sm "$SPIKE_EXTENSIONS" | cut -f1) MB"
if [ "$failures" -eq 0 ]; then echo "# all checks passed"; else echo "# $failures check(s) failed"; exit 1; fi
