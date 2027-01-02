#!/bin/sh
# The Control Plane and the web UI on the Playground (compose.control-plane.yaml).
#
#   scripts/control-plane.sh up      # build the image if needed, start both, wait until healthy
#   scripts/control-plane.sh build   # rebuild the image (Control Plane, web UI, Open Ontologies)
#   scripts/control-plane.sh token   # print the access token (for the web UI's sign-in)
#   scripts/control-plane.sh ps | logs | down
#
# It reads the dbt runs of the Dagster code location and the dlt run reports
# of the ingestion client from their volumes, read-only, as they are written:
# start it before or after them, in any order. The first build compiles Open
# Ontologies from source (about 20 minutes); later builds use the cache.
# Behind a TLS-intercepting proxy, set MG_BUILD_CA_BUNDLE to its CA file.
# Web UI on http://127.0.0.1:${MG_WEB_PORT:-8000}; for developers, the API on
# http://127.0.0.1:${MG_CONTROL_PLANE_PORT:-8090}/api/v1/ (compose.control-plane.dev.yaml; loopback only).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
dc() { "$dir/scripts/compose.sh" --progress quiet -f "$dir/compose.control-plane.yaml" -f "$dir/compose.control-plane.dev.yaml" --profile control-plane "$@"; }
build() { "$dir/scripts/images.sh" app ontology; }
case "${1:-}" in
  up) build && dc up -d --no-build --wait control-plane web ;;
  build) build ;;
  token)
    # The value scripts/init-secrets.sh generated; it never leaves this host.
    sed -n 's/^MG_CONTROL_PLANE_TOKEN=//p' "${MG_COMPOSE_SECRETS_DIR:-$dir/secrets}/compose.env"
    ;;
  ps) dc ps control-plane web ;;
  logs) dc logs control-plane web ;;
  down) dc rm -s -f web control-plane ;;
  *)
    sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//' >&2 # the header without its line for developers
    exit 2
    ;;
esac
