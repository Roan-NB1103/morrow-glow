#!/bin/sh
# Start a Dagster process with the instance storage's password (dagster.yaml
# reads it from DAGSTER_PG_PASSWORD; Dagster takes no secret files). The
# password stays out of the Compose file and of every command line.
# Usage: with-db-password.sh COMMAND [ARG...]
set -eu
file=/run/secrets/dagster_db_password
[ -s "$file" ] || { echo "error: secret dagster_db_password is missing or empty" >&2; exit 1; }
DAGSTER_PG_PASSWORD=$(cat "$file")
export DAGSTER_PG_PASSWORD
exec "$@"
