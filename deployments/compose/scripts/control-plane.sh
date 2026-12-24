#!/bin/sh
# The Control Plane on the Playground (compose.control-plane.yaml).
#
#   scripts/control-plane.sh up      # build the image if needed, start, wait until healthy
#   scripts/control-plane.sh build   # rebuild the image (Control Plane and Open Ontologies)
#   scripts/control-plane.sh ps | logs | down
#
# It reads the dbt runs of the Dagster code location and the dlt run reports
# of the ingestion client from their volumes, read-only, as they are written:
# start it before or after them, in any order. The first build compiles Open
# Ontologies from source (about 20 minutes); later builds use the cache.
# API on http://127.0.0.1:${MG_CONTROL_PLANE_PORT:-8090}/api/v1/ (loopback only).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
dc() { "$dir/scripts/compose.sh" --progress quiet -f "$dir/compose.control-plane.yaml" --profile control-plane "$@"; }
case "${1:-}" in
  up) dc up -d --wait control-plane ;;
  build) dc build control-plane ;;
  ps) dc ps control-plane ;;
  logs) dc logs control-plane ;;
  down) dc rm -s -f control-plane ;;
  *)
    sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//' >&2
    exit 2
    ;;
esac
