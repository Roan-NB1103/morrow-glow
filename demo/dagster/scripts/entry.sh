#!/bin/sh
# Container entry point of the code location (compose.dagster.yaml, service
# dagster-code).
#
# 1. Writes profiles.yml from demo/dbt/profiles.yml.in with the Compose secret
#    files, into /tmp/profile, which only the container user can read (as
#    demo/dbt/scripts/entry.sh: secrets never pass through environment
#    variables or the command line, ADR-0006). It is outside the dbt project,
#    so the copy of the project that dagster-dbt keeps as its state holds no
#    secret.
# 2. Copies the Dagster project and the dbt project to /tmp: dagster-dbt and
#    dbt write their state, target/ and logs/ next to them.
# 3. Generates dbt's manifest (`dg utils refresh-defs-state`, which runs
#    `dbt parse`), offline.
# 4. Runs the given command, by default the gRPC server that the webserver
#    loads the definitions from. Runs launched from the webserver execute in
#    new processes of this container.
set -eu
umask 077
[ "${MG_POLARIS_PRINCIPAL:-}" = mg_writer ] || {
  echo "error: the code location builds as mg_writer only" >&2
  exit 2
}
dbt_src=/opt/morrow-glow/dbt
dagster_src=/opt/morrow-glow/dagster
rm -rf /tmp/profile /tmp/dagster
mkdir -m 700 /tmp/profile /tmp/dagster
# DuckDB looks for its extensions under $HOME/.duckdb (HOME is /tmp, in
# memory); they are the checked files of the image, read-only.
mkdir -p -m 700 /tmp/.duckdb
ln -sfn /opt/morrow-glow/duckdb-extensions /tmp/.duckdb/extensions
# Python reads the secret files itself, so no value appears in an argument list.
python3 -I - "$dbt_src/profiles.yml.in" <<'PY'
import os
import re
import sys


def secret(name):
    with open(f"/run/secrets/{name}", encoding="utf-8") as handle:
        value = handle.read().rstrip("\n")
    if not re.fullmatch(r"[A-Za-z0-9]+", value):
        sys.exit(f"error: secret {name} is not alphanumeric")
    return value


values = {
    "MG_POLARIS_CLIENT_ID": "mg_writer",
    "MG_POLARIS_CLIENT_SECRET": secret("polaris_writer_secret"),
    "MG_RUSTFS_ACCESS_KEY": secret("rustfs_access_key"),
    "MG_RUSTFS_SECRET_KEY": secret("rustfs_secret_key"),
}
with open(sys.argv[1], encoding="utf-8") as handle:
    text = handle.read()
for name, value in values.items():
    text = text.replace(f"@{name}@", value)
if "@MG_" in text:
    sys.exit("error: profiles.yml.in has an unknown placeholder")
fd = os.open("/tmp/profile/profiles.yml", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as handle:
    handle.write(text)
PY
cp -R "$dagster_src/pyproject.toml" "$dagster_src/src" /tmp/dagster/
mkdir /tmp/dagster/dbt
# Only the dbt project itself: not the runtime, scripts or tests.
cp -R "$dbt_src/dbt_project.yml" "$dbt_src/catalogs.yml" "$dbt_src/macros" "$dbt_src/models" \
  "$dbt_src/data-tests" /tmp/dagster/dbt/
export DBT_PROFILES_DIR=/tmp/profile MG_DBT_PROJECT_DIR=/tmp/dagster/dbt
# The run directories' retention (src/mg_dagster/components.py) runs the
# read-only mounted script, not a copy.
export MG_DBT_RUNS_SCRIPT="$dagster_src/scripts/dbt_runs.py"
export MG_DBT_EXECUTABLE="$dagster_src/scripts/dbt" PYTHONPATH="/tmp/dagster/src:$PYTHONPATH"
cd /tmp/dagster
python3 -s -c 'import sys; sys.argv[0] = "dg"; from dagster_dg_cli.cli import main; main()' \
  utils refresh-defs-state >/tmp/refresh-defs-state.log 2>&1 || {
  cat /tmp/refresh-defs-state.log >&2
  exit 1
}
# From here on, what the code location writes may be read by its group:
# dbt's run directories in the dbt-runs volume, which the Control Plane reads
# through that group (deployments/compose/compose.control-plane.yaml). The
# profile above stays 0600 in a 0700 directory; nothing else holds a secret
# (the integration test searches the volume for every secret value).
umask 027
if [ "$#" -eq 0 ]; then
  exec python3 -s -m dagster api grpc --host 0.0.0.0 --port "${MG_DAGSTER_CODE_CONTAINER_PORT:?}" --module-name mg_dagster.definitions \
    --working-directory /tmp/dagster --location-name demo
fi
exec "$@"
