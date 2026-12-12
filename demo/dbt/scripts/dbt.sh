#!/bin/sh
# Run dbt in a container on the Playground's internal network (compose.dbt.yaml).
# Usage: demo/dbt/scripts/dbt.sh build            # as mg_writer
#        demo/dbt/scripts/dbt.sh --reader show --inline "select count(*) from lake.silver.orders"
# Environment: MG_DBT_RUNTIME (default data/local/dbt-runtime, from
# scripts/install-runtime.sh). The stack must be running and Bronze loaded
# (demo/ingestion/scripts/ingest.sh sync).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
service=dbt
if [ "${1:-}" = --reader ]; then
  service=dbt-reader
  shift
fi
MG_DBT_RUNTIME=$(CDPATH='' cd -- "${MG_DBT_RUNTIME:-$repo/data/local/dbt-runtime}" && pwd)
MG_DBT_DIR=$dir
export MG_DBT_RUNTIME MG_DBT_DIR
exec "$repo/deployments/compose/scripts/compose.sh" --progress quiet -f "$dir/compose.dbt.yaml" \
  run --rm --no-deps "$service" "$@"
