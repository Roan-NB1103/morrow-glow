#!/bin/sh
# Container entry point for the W6 dbt spike. Reads the Compose secret files
# into environment variables of the dbt process only (profiles.yml reads them
# with env_var()), copies the read-only project to /tmp because dbt writes
# target/ and logs/ next to it, and runs dbt with the given arguments.
# MG_POLARIS_PRINCIPAL selects the catalog principal: mg_writer or mg_reader.
set -eu
# dbt creates its files world-writable under the container's default umask.
umask 077
case "${MG_POLARIS_PRINCIPAL:-}" in
  mg_writer) secret_file=polaris_writer_secret ;;
  mg_reader) secret_file=polaris_reader_secret ;;
  *) echo "error: MG_POLARIS_PRINCIPAL must be mg_writer or mg_reader" >&2; exit 2 ;;
esac
MG_POLARIS_CLIENT_ID=$MG_POLARIS_PRINCIPAL
MG_POLARIS_CLIENT_SECRET=$(cat "/run/secrets/$secret_file")
MG_RUSTFS_ACCESS_KEY=$(cat /run/secrets/rustfs_access_key)
MG_RUSTFS_SECRET_KEY=$(cat /run/secrets/rustfs_secret_key)
export MG_POLARIS_CLIENT_ID MG_POLARIS_CLIENT_SECRET MG_RUSTFS_ACCESS_KEY MG_RUSTFS_SECRET_KEY
rm -rf /tmp/project
cp -R /opt/spike/project /tmp/project
cd /tmp/project
exec python3 -s -c 'import sys; sys.argv[0] = "dbt"; from dbt.cli.main import cli; cli()' "$@"
