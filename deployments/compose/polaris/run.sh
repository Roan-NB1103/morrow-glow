#!/bin/sh
# Entrypoint of the Polaris containers of the Playground.
# Usage: run.sh server     start the Polaris server (service polaris)
#        run.sh bootstrap  bootstrap realm POLARIS with the admin tool
#                          (service polaris-bootstrap); skips a realm that
#                          already exists, so it is safe on every start-up
# Polaris reads its credentials from environment variables. This wrapper reads
# them from the mounted secret files and sets them for the Java process only,
# so they never appear in `docker inspect` or in the Compose configuration.
set -eu

# secret NAME: contents of /run/secrets/NAME; stops the script if it is
# missing, unreadable or empty (call it in an assignment, so set -e applies).
secret() {
  if [ ! -r "/run/secrets/$1" ]; then
    echo "error: secret $1 is missing or unreadable" >&2
    exit 1
  fi
  v=$(cat "/run/secrets/$1")
  if [ -z "$v" ]; then
    echo "error: secret $1 is empty" >&2
    exit 1
  fi
  printf '%s' "$v"
}

run_java=/opt/jboss/container/java/run/run-java.sh

QUARKUS_DATASOURCE_PASSWORD=$(secret polaris_db_password)
export QUARKUS_DATASOURCE_PASSWORD

case ${1:-} in
  server)
    # Static S3 credentials for RustFS (credential vending is off, ADR-0002).
    AWS_ACCESS_KEY_ID=$(secret rustfs_access_key)
    AWS_SECRET_ACCESS_KEY=$(secret rustfs_secret_key)
    export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
    exec "$run_java"
    ;;
  bootstrap)
    root_secret=$(secret polaris_root_secret)
    # The credentials file goes through a pipe: printf is a shell builtin, so
    # the secret is in no command line and on no disk.
    printf '{"POLARIS":{"client-id":"root","client-secret":"%s"}}' "$root_secret" |
      "$run_java" bootstrap -f /dev/stdin
    ;;
  *)
    echo "usage: run.sh server|bootstrap" >&2
    exit 2
    ;;
esac
