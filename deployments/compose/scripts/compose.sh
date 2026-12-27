#!/bin/sh
# Run docker compose for the Playground with the generated secrets file, for
# developers and the tests: compose.dev.yaml publishes RustFS's S3 port on
# loopback. Users start the product with `morrow-glow up` instead.
# Usage: scripts/compose.sh up -d --wait | ps | logs | down
# Fails if scripts/init-secrets.sh has not been run. MG_COMPOSE_SECRETS_DIR
# overrides the secrets directory (used by tests).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
env_file="${MG_COMPOSE_SECRETS_DIR:-$dir/secrets}/compose.env"
if [ ! -f "$env_file" ]; then
  echo "error: $env_file not found; run scripts/init-secrets.sh first" >&2
  exit 1
fi
# Shared constants (ports, container user ids, ADR-0022) before the secrets, which win.
defaults="$dir/../../config/defaults.env"
exec docker compose --project-directory "$dir" --env-file "$defaults" --env-file "$env_file" -f "$dir/compose.yaml" -f "$dir/compose.dev.yaml" "$@"
