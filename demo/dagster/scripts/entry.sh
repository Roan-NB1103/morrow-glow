#!/bin/sh
# Container entry point of the code location (compose.dagster.yaml, service
# dagster-code).
#
# 1. Writes profiles.yml from demo/dbt/profiles.yml.in with the Compose secret
#    files and the shared ports and region (demo/dbt/scripts/render_config.py,
#    which also fills in catalogs.yml), into /tmp/profile, which only the container user can read (as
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
mkdir /tmp/dagster/dbt
# Python reads the secret files itself, so no value appears in an argument list.
python3 -I "$dbt_src/scripts/render_config.py" mg_writer polaris_writer_secret /tmp/profile/profiles.yml /tmp/dagster/dbt/catalogs.yml
cp -R "$dagster_src/pyproject.toml" "$dagster_src/src" /tmp/dagster/
# Only the dbt project itself: not the runtime, scripts or tests.
cp -R "$dbt_src/dbt_project.yml" "$dbt_src/macros" "$dbt_src/models" \
  "$dbt_src/data-tests" /tmp/dagster/dbt/
export DBT_PROFILES_DIR=/tmp/profile MG_DBT_PROJECT_DIR=/tmp/dagster/dbt
# The run directories' retention (src/mg_dagster/components.py) runs the
# read-only mounted script, not a copy.
export MG_DBT_RUNS_SCRIPT="$dagster_src/scripts/dbt_runs.py"
export MG_DBT_EXECUTABLE="$dagster_src/scripts/dbt" PYTHONPATH="/tmp/dagster/src:$PYTHONPATH"
cd /tmp/dagster
# The saved models that no longer fit the project are left out one by one
# (scripts/dbt), so they cannot keep the pipeline down.
python3 -s -c 'import sys; sys.argv[0] = "dg"; from dagster_dg_cli.cli import main; main()' \
  utils refresh-defs-state >/tmp/refresh-defs-state.log 2>&1 || {
  cat /tmp/refresh-defs-state.log >&2
  exit 1
}
grep -F 'warning: ' /tmp/refresh-defs-state.log >&2 || true
# From here on, what the code location writes may be read by its group:
# dbt's run directories in the dbt-runs volume, which the Control Plane reads
# through that group (deployments/compose/compose.control-plane.yaml). The
# profile above stays 0600 in a 0700 directory; nothing else holds a secret
# (the integration test searches the volume for every secret value).
umask 027
# The dbt docs site for the web UI (ADR-0031): once before the service is
# healthy, so that it is there when `morrow-glow up` returns, then again after
# each run and each change of a saved model. A failure is a warning, and the
# second command tries again.
if [ "$#" -eq 0 ]; then
  python3 -s "$dagster_src/scripts/dbt_docs.py" start || true
  python3 -s "$dagster_src/scripts/dbt_docs.py" watch &
fi
if [ "$#" -eq 0 ]; then
  # `code-server start`, not `api grpc`: it loads the definitions in a child
  # process, which a reload replaces; that is how a saved model appears.
  exec python3 -s -m dagster code-server start --host 0.0.0.0 --port "${MG_DAGSTER_CODE_CONTAINER_PORT:?}" --module-name mg_dagster.definitions \
    --working-directory /tmp/dagster --location-name demo
fi
exec "$@"
