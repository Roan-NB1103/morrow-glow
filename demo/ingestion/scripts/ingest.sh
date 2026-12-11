#!/bin/sh
# Run ingest.py in a container on the Playground's internal network, as the
# least-privilege catalog principal mg_writer (compose.ingest.yaml).
# Usage: demo/ingestion/scripts/ingest.sh batches
#        demo/ingestion/scripts/ingest.sh sync
#        demo/ingestion/scripts/ingest.sh status
#        demo/ingestion/scripts/ingest.sh load --batch YYYY-MM-DD
# Environment: MG_LANDING_DIR (default data/local/landing) and MG_INGEST_SITE
# (default data/local/ingest-site, from scripts/install-packages.sh).
# The stack must be running (deployments/compose/scripts/compose.sh up -d --wait).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
MG_LANDING_DIR=$(CDPATH='' cd -- "${MG_LANDING_DIR:-$repo/data/local/landing}" && pwd)
MG_INGEST_SITE=$(CDPATH='' cd -- "${MG_INGEST_SITE:-$repo/data/local/ingest-site}" && pwd)
MG_INGESTION_DIR=$dir
export MG_LANDING_DIR MG_INGEST_SITE MG_INGESTION_DIR
exec "$repo/deployments/compose/scripts/compose.sh" --progress quiet -f "$dir/compose.ingest.yaml" \
  run --rm --no-deps ingest "$@"
