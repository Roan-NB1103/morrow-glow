#!/bin/sh
# Copy the run reports of the dlt-runs volume (one directory per dlt load,
# written by ingest.py) to a host directory, for the metadata extractor:
#   morrow-glow extract dlt --run-dir DIR/<pipeline>/<load id> --environment playground
# Usage: demo/ingestion/scripts/export-runs.sh DIR   (DIR must be new or empty)
# Environment: as scripts/ingest.sh. The stack's project must exist; the copy
# runs in the ingest container (no network use, read only), so nothing on the
# host needs access to Docker's volume directory.
set -eu
[ $# -eq 1 ] || { echo "usage: $0 DIR" >&2; exit 2; }
target=$1
if [ -e "$target" ] && [ -n "$(ls -A "$target" 2>/dev/null)" ]; then
  echo "error: $target is not empty" >&2
  exit 1
fi
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
MG_LANDING_DIR=$(CDPATH='' cd -- "${MG_LANDING_DIR:-$repo/data/local/landing}" && pwd)
MG_INGEST_SITE=$(CDPATH='' cd -- "${MG_INGEST_SITE:-$repo/data/local/ingest-site}" && pwd)
MG_INGESTION_DIR=$dir
export MG_LANDING_DIR MG_INGEST_SITE MG_INGESTION_DIR
mkdir -p "$target"
# Hidden entries are reports still being written; they are left out.
"$repo/deployments/compose/scripts/compose.sh" --progress quiet -f "$dir/compose.ingest.yaml" \
  run --rm --no-deps -T --entrypoint tar ingest -C /var/lib/mg-dlt-runs --exclude='*/.*' -cf - . |
  tar -C "$target" -xf - --no-same-owner --no-same-permissions
echo "ok: run reports copied to $target ($(find "$target" -name load.json | wc -l) loads)"
