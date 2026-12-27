#!/bin/sh
# Dagster on the Playground stack (compose.dagster.yaml).
# Usage: demo/dagster/scripts/dagster.sh up       # start the code location, the daemon, the read-only webserver
#                                                   # and the internal one the Control Plane starts runs through
#        demo/dagster/scripts/dagster.sh launch   # queue a run of the pipeline retail_daily ("Retail daily load":
#                                                   # load new batches into Bronze, build Silver and Gold, run every
#                                                   # test), as its daily schedule does; prints the run ID
#        demo/dagster/scripts/dagster.sh maintain # queue a run of run_history_maintenance, as its daily schedule does
#        demo/dagster/scripts/dagster.sh stop     # stop all four; run history stays in the dagster-data volume
#        demo/dagster/scripts/dagster.sh export-runs DIR
#            # copy manifest.json and run_results.json of each kept dbt run
#            # from the dbt-runs volume into DIR (new or empty), for the
#            # metadata extractor (apps/cli: extract dbt)
#        demo/dagster/scripts/dagster.sh prune-runs [--keep N] [--dry-run]
#            # keep the newest N dbt run directories (default 50), remove the
#            # others; run_history_maintenance does this daily with N from MG_DBT_RUNS_KEEP
# The webserver is at http://127.0.0.1:${MG_DAGSTER_PORT:-3000}, on this machine only.
# Environment: MG_DAGSTER_SITE (default data/local/dagster-site, from
# scripts/install-packages.sh) and MG_DBT_RUNTIME (default
# data/local/dbt-runtime, from demo/dbt/scripts/install-runtime.sh).
# The stack must be running; the landing batches are in MG_LANDING_DIR
# (default data/local/landing, from demo/generator/generate.py).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
MG_DAGSTER_SITE=$(CDPATH='' cd -- "${MG_DAGSTER_SITE:-$repo/data/local/dagster-site}" && pwd)
MG_DBT_RUNTIME=$(CDPATH='' cd -- "${MG_DBT_RUNTIME:-$repo/data/local/dbt-runtime}" && pwd)
MG_DAGSTER_DIR=$dir
MG_DBT_DIR=$repo/demo/dbt
# The Bronze ingestion that the pipeline runs (demo/ingestion/scripts/ingest.sh).
MG_LANDING_DIR=$(CDPATH='' cd -- "${MG_LANDING_DIR:-$repo/data/local/landing}" && pwd)
MG_INGEST_SITE=$(CDPATH='' cd -- "${MG_INGEST_SITE:-$repo/data/local/ingest-site}" && pwd)
MG_INGESTION_DIR=$repo/demo/ingestion
export MG_DAGSTER_SITE MG_DBT_RUNTIME MG_DAGSTER_DIR MG_DBT_DIR MG_LANDING_DIR MG_INGEST_SITE MG_INGESTION_DIR
dc() {
  "$repo/deployments/compose/scripts/compose.sh" --progress quiet -f "$repo/demo/ingestion/compose.ingest.yaml" \
    -f "$dir/compose.dagster.yaml" --profile dagster "$@"
}
# scripts/dbt_runs.py in the code location's container, on the dbt-runs volume
# (DBT_TARGET_PATH in compose.dagster.yaml). -I: the standard library only.
runs() {
  cmd=$1
  shift
  dc exec -T dagster-code python3 -I /opt/morrow-glow/dagster/scripts/dbt_runs.py "$cmd" "$@" /var/lib/mg-dbt-runs
}
usage() {
  echo "usage: $0 up | launch | maintain | stop | export-runs DIR | prune-runs [--keep N] [--dry-run]" >&2
  exit 2
}
# launch JOB: submit a run of JOB, tagged as started from the command line; print its ID.
launch() {
  run_id=$(python3 -I -c 'import uuid; print(uuid.uuid4())')
  dc exec -T dagster-code python3 -s -m dagster job launch --job "$1" \
    --workspace /opt/morrow-glow/dagster/workspace.yaml --run-id "$run_id" \
    --tags '{"morrow-glow/trigger": "command_line"}' >&2
  echo "$run_id"
}
case "${1:-}" in
  up)
    dc up -d --wait --wait-timeout 300 dagster-webserver dagster-webserver-ops dagster-daemon
    echo "ok: Dagster webserver (read-only) at http://127.0.0.1:${MG_DAGSTER_PORT:-3000}"
    ;;
  launch)
    # The webserver accepts no mutations (README.md, "Security"), so the run is
    # submitted from the code location's container. It joins the run queue;
    # the daemon starts it through the same gRPC server and run launcher that
    # a webserver would use. A retry materializes only the assets this run
    # did not (README.md, "Runs, failures and retries").
    launch retail_daily
    ;;
  maintain)
    launch run_history_maintenance
    ;;
  stop)
    dc stop dagster-webserver dagster-webserver-ops dagster-daemon dagster-code
    ;;
  export-runs)
    [ $# -eq 2 ] || usage
    out=$2
    if [ -e "$out" ] && ! { [ -d "$out" ] && [ -z "$(ls -A -- "$out")" ]; }; then
      echo "error: $out exists and is not an empty directory" >&2
      exit 2
    fi
    # Through a file, so that a failure of the archive step stops the script
    # (POSIX sh has no pipefail). The archive holds only the two JSON files of
    # each run directory, with relative names and mode 0644.
    tmp=$(mktemp)
    trap 'rm -f "$tmp"' EXIT
    runs tar >"$tmp"
    mkdir -p -- "$out"
    tar -C "$out" -xf "$tmp" --no-same-owner
    echo "ok: dbt run artifacts in $out"
    ;;
  prune-runs)
    shift
    runs prune "$@"
    ;;
  *)
    usage
    ;;
esac
