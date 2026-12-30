#!/bin/sh
# Container entry point of the dbt client (compose.dbt.yaml). Writes
# profiles.yml from the template profiles.yml.in with the Compose secret files
# and the shared ports and region (render_config.py, which also fills in catalogs.yml),
# into a directory only the container user can read (secrets never pass through
# environment variables or the command line, ADR-0006), copies the read-only
# project to /tmp because dbt writes target/ and logs/ next to it, and runs dbt
# with the given arguments.
# MG_POLARIS_PRINCIPAL selects the catalog principal: mg_writer or mg_reader.
set -eu
# dbt creates its files world-writable under the container's default umask.
umask 077
case "${MG_POLARIS_PRINCIPAL:-}" in
  mg_writer) catalog_secret=polaris_writer_secret ;;
  mg_reader) catalog_secret=polaris_reader_secret ;;
  *) echo "error: MG_POLARIS_PRINCIPAL must be mg_writer or mg_reader" >&2; exit 2 ;;
esac
project=/opt/morrow-glow/dbt
rm -rf /tmp/profile /tmp/project
mkdir -m 700 /tmp/profile /tmp/project
# DuckDB looks for its extensions under $HOME/.duckdb (HOME is /tmp, in
# memory); they are the checked files of the image, read-only.
mkdir -p -m 700 /tmp/.duckdb
ln -sfn /opt/morrow-glow/duckdb-extensions /tmp/.duckdb/extensions
# Python reads the secret files itself, so no value appears in an argument list.
python3 -I "$project/scripts/render_config.py" "$MG_POLARIS_PRINCIPAL" "$catalog_secret" /tmp/profile/profiles.yml /tmp/project/catalogs.yml
# Only the dbt project itself: not the runtime, scripts or tests.
cp -R "$project/dbt_project.yml" "$project/macros" "$project/models" "$project/data-tests" /tmp/project/
# Vendored dbt packages, if any (README.md, "Packages"): packages.yml lists only
# local packages under vendor/ (tests/check_packages.py), which dbt installs
# into the copy without network before each command.
for extra in packages.yml vendor; do
  if [ -e "$project/$extra" ]; then cp -R "$project/$extra" /tmp/project/; fi
done
cd /tmp/project
export DBT_PROFILES_DIR=/tmp/profile
exec python3 -s -c 'import sys; sys.argv[0] = "dbt"; from dbt.cli.main import cli; cli()' "$@"
