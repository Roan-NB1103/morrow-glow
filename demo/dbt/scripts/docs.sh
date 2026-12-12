#!/bin/sh
# Generate the dbt docs site (README.md, "Docs") and copy it to a directory on
# the host. dbt compiles the project as mg_reader, which cannot write, and
# writes a static site: index.html, assets/ and the project's metadata as
# Parquet files in info_schema/.
# Usage: demo/dbt/scripts/docs.sh OUT_DIR     # OUT_DIR must not exist yet
# Environment: as scripts/dbt.sh (MG_DBT_RUNTIME; the stack running, Bronze
# loaded and the models built).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
[ $# -eq 1 ] || { echo "usage: $0 OUT_DIR" >&2; exit 2; }
out=$1
if [ -e "$out" ]; then
  echo "error: $out exists; give a new directory" >&2
  exit 1
fi
MG_DBT_RUNTIME=$(CDPATH='' cd -- "${MG_DBT_RUNTIME:-$repo/data/local/dbt-runtime}" && pwd)
MG_DBT_DIR=$dir
export MG_DBT_RUNTIME MG_DBT_DIR
dc() { "$repo/deployments/compose/scripts/compose.sh" --progress quiet -f "$dir/compose.dbt.yaml" "$@"; }

# /tmp in the container is a tmpfs, which `docker cp` does not see; the site
# is streamed out with tar from a container that stays up for that.
name="mg-dbt-docs-$$"
cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
dc run -d --no-deps --name "$name" --entrypoint sleep dbt-reader infinity >/dev/null
docker exec "$name" /opt/morrow-glow/dbt/scripts/entry.sh docs generate --output-dir /tmp/docs
mkdir -p "$out"
docker exec "$name" tar -C /tmp/docs -cf - . | tar -C "$out" -xf -
echo "Docs site in $out. View it on loopback only, for example:"
echo "  python3 -m http.server --bind 127.0.0.1 --directory $out 8080"
