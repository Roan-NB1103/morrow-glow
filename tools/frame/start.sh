#!/usr/bin/env bash
# For developers: the application frame from source, with one command: the
# Control Plane on 127.0.0.1:8090 and the web UI on 127.0.0.1:8000, both on
# loopback only. Users start the product with `morrow-glow up` (apps/cli).
#
#   tools/frame/start.sh            # sample runs: the connectors' committed demo fixtures
#   MG_DBT_RUNS=dir MG_DLT_RUNS=dir tools/frame/start.sh   # your exported Playground runs
#   MG_PLAYGROUND=1 tools/frame/start.sh   # the web UI only, from this checkout, on 127.0.0.1:8001,
#                                          # on the Playground's Control Plane (deployments/compose/
#                                          # scripts/control-plane.sh up), beside its own web UI on 8000
#   MG_DAGSTER_URL=http://HOST:PORT tools/frame/start.sh   # the Runs screen on a Dagster
#                                          # webserver that accepts mutations (without it, the
#                                          # screen says there is no orchestrator)
#
# Sign in with the install's access token (ADR-0011, Local mode). For the
# frame it is generated once into ~/.config/morrow-glow/frame-token (mode
# 0600, kept across starts); on the Playground, scripts/control-plane.sh token
# prints it. The token is never printed by this script.
#
# The Ontology screen needs the pinned Open Ontologies binary: built once by
# tools/frame/open-ontologies.sh (about 20 minutes) and found in its cache, or
# named by MG_OPEN_ONTOLOGIES. Without it the screen says it is not configured.
#
# Ctrl-C stops both. APP_KEY is generated for this start, kept in the
# environment of the web process only, and never printed or written to disk.
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
# Shared constants (ports; ADR-0022): the same ports as in the containers.
# shellcheck source=SCRIPTDIR/../../config/defaults.env
. "$root/config/defaults.env"
cp_port=$MG_CONTROL_PLANE_CONTAINER_PORT
web_port=$MG_WEB_CONTAINER_PORT
# The Playground's own web UI (compose.control-plane.yaml) has that port, so
# the frame's takes the next one.
[[ -z ${MG_PLAYGROUND:-} ]] || web_port=${MG_FRAME_WEB_PORT:-$((MG_WEB_CONTAINER_PORT + 1))}

die() { echo "start: $*" >&2; exit 1; }

for tool in cargo npm curl; do
  command -v "$tool" > /dev/null || die "$tool not found (README: Rust 1.99.0, Node.js 22.18 or later)"
done
playground=${MG_PLAYGROUND:-}
ports=("$web_port")
[[ -n $playground ]] || ports+=("$cp_port")
for port in "${ports[@]}"; do
  if curl -s -o /dev/null --max-time 1 "http://127.0.0.1:$port/"; then
    die "port $port on 127.0.0.1 is in use; stop what runs there first"
  fi
done

work=$(mktemp -d "${TMPDIR:-/tmp}/mg-frame.XXXXXX")
pids=()
# shellcheck disable=SC2329 # called by the EXIT trap
stop() {
  trap - EXIT INT TERM
  for pid in "${pids[@]}"; do kill "$pid" 2> /dev/null || true; done
  wait 2> /dev/null || true
  rm -rf "$work"
}
trap stop EXIT
trap 'exit 130' INT TERM

# The access token: the Playground's, or one generated once for the frame.
if [[ -n $playground ]]; then
  # The host port that compose.control-plane.dev.yaml publishes.
  cp_port=${MG_CONTROL_PLANE_PORT:-$MG_CONTROL_PLANE_CONTAINER_PORT}
  token_file=$work/token
  (umask 077 && "$root/deployments/compose/scripts/control-plane.sh" token > "$token_file")
  [[ -s $token_file ]] || die "no Playground token; run deployments/compose/scripts/init-secrets.sh and control-plane.sh up"
  token_note="the Playground's token (deployments/compose/scripts/control-plane.sh token)"
else
  token_dir=${XDG_CONFIG_HOME:-$HOME/.config}/morrow-glow
  token_file=$token_dir/frame-token
  if [[ ! -s $token_file ]]; then
    (umask 077 && mkdir -p "$token_dir" && LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "$MG_BEARER_GENERATED_CHARS" > "$token_file")
  fi
  chmod 600 "$token_file"
  token_note="the token in $token_file"
fi

# Runs to show: exported Playground runs, else sample runs laid out from the
# connectors' fixtures (the same layout as the Control Plane's tests).
if [[ -n "${MG_DBT_RUNS:-}" || -n "${MG_DLT_RUNS:-}" ]]; then
  dbt_runs=${MG_DBT_RUNS:?set both MG_DBT_RUNS and MG_DLT_RUNS}
  dlt_runs=${MG_DLT_RUNS:?set both MG_DBT_RUNS and MG_DLT_RUNS}
  source_note="your runs"
else
  dbt_runs=$work/dbt-runs
  dlt_runs=$work/dlt-runs
  fixtures=$root/connectors/dbt/tests/fixtures/demo-2026-12-13
  # The newest run is the one shown; `touch -t` (POSIX) orders them on Linux and macOS.
  for run in "failure dbt_build-aaaaaaa-0000001 202612131245" "success dbt_build-bbbbbbb-0000002 202612131300"; do
    read -r fixture name stamp <<< "$run"
    mkdir -p "$dbt_runs/$name"
    cp "$fixtures/$fixture/manifest.json" "$fixtures/$fixture/run_results.json" "$dbt_runs/$name/"
    touch -t "$stamp" "$dbt_runs/$name"
  done
  cp -R "$root/connectors/dlt/tests/fixtures/demo-2026-12-16/runs" "$dlt_runs"
  source_note="sample runs (committed demo fixtures)"
fi

ontology=()
oo=${MG_OPEN_ONTOLOGIES:-}
if [[ -z $oo ]]; then
  oo=$(sed -n 's/^COMMIT=//p' "$root/tools/frame/open-ontologies.sh")
  oo=${XDG_CACHE_HOME:-$HOME/.cache}/morrow-glow/open-ontologies-$oo/target/release/open-ontologies
fi
if [[ -x $oo ]]; then
  ontology=(--ontology "$root/demo/ontology/retail.ttl" --open-ontologies "$oo")
else
  echo "start: no Open Ontologies binary; the Ontology screen stays empty (build it: tools/frame/open-ontologies.sh)"
fi

echo "start: building (first run takes a few minutes)"
(cd "$root" && cargo build --locked --quiet -p morrow-glow-control-plane)
(
  cd "$root/apps/web"
  if [[ ! -d node_modules || package-lock.json -nt node_modules ]]; then npm ci --no-audit --no-fund --silent; fi
  npm run --silent build > "$work/vite.log" 2>&1 || { cat "$work/vite.log" >&2; exit 1; }
  cargo build --locked --quiet
)

wait_for() { # url, name
  for _ in $(seq 1 50); do # up to about 60 s, with the 1 s probes
    curl -sf -o /dev/null --max-time 1 "$1" && return 0
    sleep 0.2
  done
  die "$2 did not answer at $1"
}

if [[ -z $playground ]]; then
  "$root/target/debug/morrow-glow-control-plane" --listen "127.0.0.1:$cp_port" --token-file "$token_file" \
    --dbt-runs "$dbt_runs" --dbt-catalogs "$root/demo/dbt/catalogs.yml" --dlt-runs "$dlt_runs" \
    --metrics "$root/demo/dbt/golden/demo.json" ${ontology[@]+"${ontology[@]}"} \
    ${MG_DAGSTER_URL:+--dagster-url "$MG_DAGSTER_URL"} \
    > "$work/control-plane.log" 2>&1 &
  pids+=($!)
else
  : > "$work/control-plane.log"
fi
wait_for "http://127.0.0.1:$cp_port/api/v1/health" "Control Plane"

(
  cd "$root/apps/web"
  APP_KEY="base64:$(head -c 32 /dev/urandom | base64)" \
    APP_URL="http://127.0.0.1:$web_port" SERVER_HOST=127.0.0.1 SERVER_PORT=$web_port \
    CONTROL_PLANE_URL="http://127.0.0.1:$cp_port" CONTROL_PLANE_TOKEN_FILE="$token_file" \
    exec ./target/debug/morrow-glow-web
) > "$work/web.log" 2>&1 &
pids+=($!)
wait_for "http://127.0.0.1:$web_port/up" "web UI"

[[ -z $playground ]] || source_note="the Playground's live runs"
echo "start: open http://127.0.0.1:$web_port and sign in with $token_note"
echo "start: data: $source_note; Ctrl-C stops"
wait -n "${pids[@]}" || true
echo "start: a process ended; logs:" >&2
tail -n 20 "$work/control-plane.log" "$work/web.log" >&2 # the end of each log
exit 1
