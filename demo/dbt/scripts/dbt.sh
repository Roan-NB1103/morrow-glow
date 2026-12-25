#!/bin/sh
# Run dbt in a container on the Playground's internal network (compose.dbt.yaml).
# Usage: demo/dbt/scripts/dbt.sh build            # as mg_writer
#        demo/dbt/scripts/dbt.sh --reader show --inline "select count(*) from lake.silver.orders"
# The pipeline image is built first (deployments/compose/scripts/images.sh).
# The stack must be running and Bronze loaded
# (demo/ingestion/scripts/ingest.sh sync).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
service=dbt
if [ "${1:-}" = --reader ]; then
  service=dbt-reader
  shift
fi
"$repo/deployments/compose/scripts/images.sh" pipeline
exec "$repo/deployments/compose/scripts/compose.sh" --progress quiet -f "$dir/compose.dbt.yaml" \
  run --rm --no-deps "$service" "$@"
