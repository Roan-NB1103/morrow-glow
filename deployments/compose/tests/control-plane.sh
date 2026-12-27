#!/bin/sh
# End-to-end test of the Control Plane on the Playground (roadmap re-plan
# 2026-12-24, A1): it reads the pipeline's own run volumes while the pipeline
# runs, in a throwaway Compose project.
#
#   deployments/compose/tests/control-plane.sh
#
# 1. builds the image; starts the Playground, the Dagster services and the
#    Control Plane, which finds no run yet;
# 2. loads Bronze with dlt and runs every asset with Dagster;
# 3. without restarting it, the Control Plane shows that dlt load and that dbt
#    run (Overview, catalog and lineage, ontology check), then a second run as soon as it ends;
# 4. checks its container: non-root, read-only root file system, no
#    capabilities, the run volumes read-only, the port on 127.0.0.1 only;
#    every route but the health check refuses a request without the token.
# Needs Docker, about 1.5 GB of packages (installed from recorded hashes as
# for the Dagster test) and 20 to 40 minutes. MG_DAGSTER_SITE, MG_DBT_RUNTIME
# and MG_INGEST_SITE reuse installed packages; MG_BUILD_CA_BUNDLE as for
# scripts/control-plane.sh.
set -u
compose_dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$compose_dir/../.." && pwd)
dagster=$repo/demo/dagster
dbt=$repo/demo/dbt
ingestion=$repo/demo/ingestion
project="mg-cp-$$"
work=$(mktemp -d)
failures=0

export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets"
export MG_DAGSTER_DIR="$dagster" MG_DBT_DIR="$dbt" MG_INGESTION_DIR="$ingestion" MG_LANDING_DIR="$work/landing"
export MG_RUSTFS_S3_PORT="${MG_TEST_S3_PORT:-19751}" MG_DAGSTER_PORT="${MG_TEST_DAGSTER_PORT:-13051}"
export MG_CONTROL_PLANE_PORT="${MG_TEST_CONTROL_PLANE_PORT:-18091}"
api="http://127.0.0.1:$MG_CONTROL_PLANE_PORT/api/v1"

dc() {
  "$compose_dir/scripts/compose.sh" --progress quiet -f "$ingestion/compose.ingest.yaml" -f "$dbt/compose.dbt.yaml" \
    -f "$dagster/compose.dagster.yaml" -f "$compose_dir/compose.control-plane.yaml" "$@"
}
ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }
show() { sed 's/^/#   /' "$@"; }
# The token goes to curl in a header file, never in its argument list.
get() { curl -sf --max-time 30 -H "@$work/auth" "$api/$1"; }
# json PATH EXPR: evaluates EXPR on the answer of GET PATH (python, d = answer).
json() { get "$1" | python3 -I -c "import json,sys; d=json.load(sys.stdin); print($2)"; }

cleanup() {
  dc --profile dbt --profile ingest --profile dagster --profile control-plane down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "# Control Plane test project $project"
install() { # variable, script, directory
  eval "value=\${$1:-}"
  if [ -n "$value" ]; then export "$1"; return 0; fi
  "$2" "$work/$3" >"$work/install-$3.log" 2>&1 || { not_ok "$3 installed from recorded hashes"; show "$work/install-$3.log"; exit 1; }
  export "$1=$work/$3"
}
install MG_DAGSTER_SITE "$dagster/scripts/install-packages.sh" dagster-site
install MG_DBT_RUNTIME "$dbt/scripts/install-runtime.sh" dbt-runtime
install MG_INGEST_SITE "$ingestion/scripts/install-packages.sh" ingest-site

python3 "$repo/demo/generator/generate.py" generate --config "$repo/demo/generator/tests/small-cdc.toml" \
  --out "$MG_LANDING_DIR" >/dev/null
chmod -R a+rX "$work"
"$compose_dir/scripts/init-secrets.sh" >/dev/null
(umask 077 && printf 'Authorization: Bearer %s\n' "$("$compose_dir/scripts/control-plane.sh" token)" >"$work/auth")

start=$(date +%s)
if "$compose_dir/scripts/control-plane.sh" build >"$work/build.log" 2>&1; then
  ok "image built ($(($(date +%s) - start)) s)"
else
  not_ok "image built"; show "$work/build.log"; exit 1
fi
if dc up -d --wait --wait-timeout 240 >"$work/up.log" 2>&1 && dc wait lakehouse-bootstrap >>"$work/up.log" 2>&1 &&
  "$dagster/scripts/dagster.sh" up >>"$work/up.log" 2>&1 &&
  dc run --rm --no-deps dlt-runs-init >>"$work/up.log" 2>&1 &&
  "$compose_dir/scripts/control-plane.sh" up >>"$work/up.log" 2>&1; then
  ok "Playground, Dagster and the Control Plane start; the Control Plane is healthy"
else
  not_ok "Playground, Dagster and the Control Plane start"; show "$work/up.log"
  dc logs control-plane 2>&1 | tail -20 | show; exit 1
fi
runs=$(json overview 'd["dbt"]["runs"]' 2>&1)
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$api/overview")
[ "$code" = 401 ] && ok "without the token the API answers 401" || not_ok "without the token the API answers 401 (got $code)"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$api/health")
[ "$code" = 200 ] && ok "the health check needs no token" || not_ok "the health check needs no token (got $code)"
[ "$runs" = 0 ] && ok "before any run the Overview shows no dbt run" || not_ok "no dbt run before any run (found: $runs)"

if dc run --rm --no-deps ingest sync >"$work/sync.out" 2>&1; then ok "Bronze loaded with dlt"; else not_ok "Bronze loaded"; show "$work/sync.out"; fi
batch=$(json overview 'd["dlt"]["last_load"]["attributes"]["batch"]["date"]' 2>&1)
[ -n "$batch" ] && [ "$batch" != None ] && ok "the dlt load shows up without a restart (last batch $batch)" ||
  not_ok "the dlt load shows up without a restart (found: $batch)"

run_status() { # run id → status, from the read-only webserver's GraphQL API
  curl -sf --max-time 10 -H 'Content-Type: application/json' \
    --data "{\"query\":\"{ runOrError(runId: \\\"$1\\\") { ... on Run { status } } }\"}" \
    "http://127.0.0.1:$MG_DAGSTER_PORT/graphql" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["data"]["runOrError"].get("status"))'
}
wait_run() { # run id, seconds
  i=0
  while [ "$i" -lt "$2" ]; do
    s=$(run_status "$1" 2>/dev/null)
    case "$s" in SUCCESS | FAILURE | CANCELED) echo "$s"; return ;; esac
    sleep 5; i=$((i + 5))
  done
  echo timeout
}
for n in 1 2; do
  if run_id=$("$dagster/scripts/dagster.sh" launch 2>"$work/launch-$n.err"); then
    status=$(wait_run "$run_id" 900)
    [ "$status" = SUCCESS ] && ok "Dagster run $n succeeded" || not_ok "Dagster run $n succeeded (status $status)"
  else
    not_ok "Dagster run $n launched"; show "$work/launch-$n.err"
  fi
  runs=$(json overview 'd["dbt"]["runs"]' 2>&1)
  outcome=$(json overview 'd["dbt"]["last_run"]["attributes"]["outcome"]' 2>&1)
  [ "$runs" -ge "$n" ] 2>/dev/null && [ "$outcome" = success ] &&
    ok "after run $n the Overview shows $runs dbt runs, the newest a success, without a restart" ||
    not_ok "after run $n the Overview shows the new dbt run (runs $runs, outcome $outcome)"
done
tables=$(json catalog 'len(d["tables"])' 2>&1)
[ "$tables" -gt 10 ] 2>/dev/null && ok "the catalog lists the run's $tables tables" || not_ok "the catalog lists the run's tables (found: $tables)"
edges=$(json catalog 'len(d["edges"])' 2>&1)
[ "$edges" -gt 10 ] 2>/dev/null && ok "the lineage has $edges edges" || not_ok "the lineage has edges (found: $edges)"
found=$(json ontology 'd["catalog_check"]["tables"]["found"]' 2>&1)
[ "$found" = 7 ] && ok "the ontology's 7 table mappings are found in the live run" || not_ok "ontology mappings checked against the live run (found: $found)"

c=$(dc ps -q control-plane)
cfg=$(docker inspect -f '{{.Config.User}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.CapDrop}} {{.HostConfig.SecurityOpt}}' "$c")
[ "$cfg" = "10030:10030 true [ALL] [no-new-privileges:true]" ] && ok "non-root, read-only root, no capabilities, no new privileges" ||
  not_ok "container hardening (found: $cfg)"
bind=$(docker inspect -f '{{range $p, $b := .NetworkSettings.Ports}}{{range $b}}{{.HostIp}}:{{.HostPort}} {{end}}{{end}}' "$c")
[ "$bind" = "127.0.0.1:$MG_CONTROL_PLANE_PORT " ] && ok "published on 127.0.0.1 only" || not_ok "published on 127.0.0.1 only (found: $bind)"
mounts=$(docker inspect -f '{{range .Mounts}}{{if eq .Type "volume"}}{{.Destination}}:{{.RW}} {{end}}{{end}}' "$c")
case "$mounts" in
  *:true*) not_ok "run volumes mounted read-only (found: $mounts)" ;;
  *) ok "run volumes mounted read-only ($mounts)" ;;
esac
# The token is in no container's configuration (environment, command, labels).
token=$(sed -n 's/^Authorization: Bearer //p' "$work/auth")
if docker inspect "$c" "$(dc ps -aq control-plane-secrets)" | grep -qF "$token"; then
  not_ok "the token is in no container's configuration"
else
  ok "the token is in no container's configuration"
fi
token=

echo "# $failures failure(s)"
[ "$failures" = 0 ]
