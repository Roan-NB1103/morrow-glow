#!/bin/sh
# W7 spike ("basic execution lineage/provenance"): which facts tie a job run to
# the Iceberg table versions (snapshots) it produced, in the demo as it is.
#
#   1. a throwaway Playground with Dagster; the small generator configuration
#      loaded into Bronze through day $split by the dlt ingestion, then one
#      Dagster run (dbt build); then the remaining days and a second run;
#   2. every snapshot of every Bronze, Silver and Gold table, read through the
#      Polaris catalog (snapshots.py, in the ingestion's container), after the
#      first run and at the end;
#   3. the dlt load IDs that `ingest.py sync` reported, the Dagster runs'
#      start and end, and dbt's run_results.json of each run;
#   4. analyze.py: what each snapshot records about its writer, and whether
#      each snapshot can be tied to exactly one dlt load or one dbt model run.
#
# Needs on the host: docker with compose, python3 3.11+. MG_DAGSTER_SITE,
# MG_DBT_RUNTIME and MG_INGEST_SITE reuse installed directories; otherwise the
# packages are installed from their recorded hashes. Prints TAP-style lines and
# writes results.json to MG_SPIKE_OUT (default: this directory). Removes its
# project, volumes and files at the end; MG_SPIKE_RAW=DIR keeps analyze.py's
# inputs there (python3 analyze.py --work DIR --out FILE analyzes them again).
set -u
dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
compose_dir=$repo/deployments/compose
config=$repo/demo/generator/tests/small.toml
split=${MG_SPIKE_SPLIT_DAY:-5}
out=${MG_SPIKE_OUT:-$dir}
project="mg-prov-$$"
work=$(mktemp -d)
failures=0

export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets"
export MG_DAGSTER_DIR="$repo/demo/dagster" MG_DBT_DIR="$repo/demo/dbt" MG_INGESTION_DIR="$repo/demo/ingestion"
export MG_LANDING_DIR="$work/landing"
export MG_RUSTFS_S3_PORT="${MG_TEST_S3_PORT:-19950}" MG_DAGSTER_PORT="${MG_TEST_DAGSTER_PORT:-13150}"
url="http://127.0.0.1:$MG_DAGSTER_PORT/graphql"

ok() { echo "ok - $1"; }
not_ok() { echo "not ok - $1"; failures=$((failures + 1)); }
show() { sed 's/^/#   /' "$@"; }
dc() {
  "$compose_dir/scripts/compose.sh" --progress quiet -f "$MG_INGESTION_DIR/compose.ingest.yaml" \
    -f "$MG_DBT_DIR/compose.dbt.yaml" -f "$MG_DAGSTER_DIR/compose.dagster.yaml" "$@"
}
ingest() { "$repo/demo/ingestion/scripts/ingest.sh" "$@"; }
dagster() { "$repo/demo/dagster/scripts/dagster.sh" "$@"; }
assets() { python3 "$repo/demo/dagster/tests/check_assets.py" "$@"; }

cleanup() {
  dc --profile dbt --profile ingest --profile dagster down -v --remove-orphans >/dev/null 2>&1 || true
  # MG_SPIKE_RAW=DIR keeps analyze.py's inputs (no secret in them), to analyze again without a new run.
  if [ -n "${MG_SPIKE_RAW:-}" ]; then
    mkdir -p "$MG_SPIKE_RAW" && (cd "$work" && cp -R snapshots*.json sync* run*.json run*.id dbt "$MG_SPIKE_RAW"/ 2>/dev/null)
  fi
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "# Run provenance spike, project $project (config $(basename "$config"), split after day $split)"

# Packages from their recorded hashes, unless given.
install() { # VAR SCRIPT DIR
  if eval "[ -n \"\${$1:-}\" ]"; then
    export "${1?}"
  elif "$2" "$work/$3" >"$work/install-$3.log" 2>&1; then
    eval "export $1=\"\$work/\$3\""
  else
    not_ok "$3 installed from recorded hashes"
    show "$work/install-$3.log"
    exit 1
  fi
}
install MG_DAGSTER_SITE "$repo/demo/dagster/scripts/install-packages.sh" dagster-site
install MG_DBT_RUNTIME "$repo/demo/dbt/scripts/install-runtime.sh" dbt-runtime
install MG_INGEST_SITE "$repo/demo/ingestion/scripts/install-packages.sh" ingest-site

# 1. The stack, the first days, the first run; the remaining days, the second run.
python3 "$repo/demo/generator/generate.py" generate --config "$config" --out "$MG_LANDING_DIR" --through-day "$split" >/dev/null
chmod -R a+rX "$work"
"$compose_dir/scripts/init-secrets.sh" >/dev/null
if dc up -d --wait --wait-timeout 240 >"$work/up.log" 2>&1 && dc wait lakehouse-bootstrap >>"$work/up.log" 2>&1 &&
  dagster up >>"$work/up.log" 2>&1; then
  ok "Playground and Dagster started"
else
  not_ok "Playground and Dagster started"
  show "$work/up.log"
  exit 1
fi
# phase N: load what is new in landing, then one Dagster run of every asset.
phase() {
  date +%s.%N >"$work/sync$1.start"
  if ingest sync >"$work/sync$1.json" 2>"$work/sync$1.err"; then
    date +%s.%N >"$work/sync$1.end"
    ok "phase $1: ingest sync"
  else
    not_ok "phase $1: ingest sync"
    show "$work/sync$1.err"
    exit 1
  fi
  if run_id=$(dagster launch 2>"$work/launch$1.err") &&
    assets wait "$url" "$run_id" 600 >"$work/run$1.json" && grep -q '"status": "SUCCESS"' "$work/run$1.json"; then
    echo "$run_id" >"$work/run$1.id"
    ok "phase $1: Dagster run $run_id succeeded"
  else
    not_ok "phase $1: Dagster run succeeded"
    show "$work/launch$1.err" "$work/run$1.json" 2>/dev/null
    exit 1
  fi
}
# Every snapshot, through the catalog, from the ingestion's container.
snapshots() { # FILE
  if dc run --rm --no-deps -v "$dir:/spike:ro" --entrypoint python ingest -s /spike/snapshots.py \
    >"$work/$1" 2>"$work/$1.err"; then
    ok "$1: snapshots of every Bronze, Silver and Gold table read through the catalog"
  else
    not_ok "$1: snapshots read through the catalog"
    show "$work/$1.err"
    exit 1
  fi
}
phase 1
snapshots snapshots1.json
python3 "$repo/demo/generator/generate.py" generate --config "$config" --out "$MG_LANDING_DIR" >/dev/null
chmod -R a+rX "$MG_LANDING_DIR"
phase 2

# 2. Every snapshot at the end (snapshots1.json holds them after the first run).
snapshots snapshots.json

# 3. dbt's run_results.json and manifest.json of each run, from the code location.
mkdir "$work/dbt"
dc exec -T dagster-code sh -c 'cd /tmp/dagster && find . -path "*/target/*" \( -name run_results.json -o -name manifest.json \) -print0 |
  xargs -0 tar -cf -' 2>"$work/dbt.err" | tar -C "$work/dbt" -xf -
if [ "$(find "$work/dbt" -name run_results.json | wc -l)" -eq 2 ]; then
  ok "dbt's run_results.json of both runs copied"
else
  not_ok "dbt's run_results.json of both runs copied ($(find "$work/dbt" -name run_results.json | wc -l) found)"
  show "$work/dbt.err"
fi

# 4. The analysis.
python3 -I "$dir/analyze.py" --work "$work" --out "$out/results.json" >"$work/analyze.out" 2>&1
status=$?
cat "$work/analyze.out"
failures=$((failures + $(grep -c '^not ok' "$work/analyze.out")))
[ "$status" -eq 0 ] || not_ok "analyze.py stopped with exit status $status"

if [ "$failures" -eq 0 ]; then echo "# all checks passed"; else echo "# $failures check(s) failed"; exit 1; fi
