#!/bin/sh
# Spike (ADR-0021, E2): what a run started in a fresh container of the
# pipeline image pays before its first step, part by part.
#
#   1. container: create, start and remove a container that runs `true`;
#   2. imports: Python with dagster and dagster-dbt imported (what a run
#      worker imports before it loads the code location);
#   3. parse: copy the projects and generate dbt's manifest
#      (`dg utils refresh-defs-state`, as scripts/entry.sh does);
#   4. load: build the code location's definitions from that manifest
#      (what a run worker does on every start).
#
# Each part runs ROUNDS times in new containers, with no network, as the
# container user; the median is printed. With --double, the dbt project gets
# a copy of every SQL model under a new name first, to see how parse and load
# grow with the number of models (the tests are not copied).
#
# Usage: spikes/e2-run-launcher/startup.sh [--double]
set -eu
repo=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
# shellcheck source=SCRIPTDIR/../../config/defaults.env
. "$repo/config/defaults.env"
image=$(sed -n 's/^  image: //p' "$repo/demo/dagster/compose.dagster.yaml" | head -1)
rounds=5 # enough for a stable median on an idle machine; each round is a new container
double=no
[ "${1:-}" = --double ] && double=yes

run() {
  docker run --rm --network none --user "$MG_DAGSTER_UID:$MG_DAGSTER_GID" \
    --tmpfs "/tmp:uid=$MG_DAGSTER_UID,gid=$MG_DAGSTER_GID,mode=0700" \
    -e HOME=/tmp -e PYTHONPATH=/opt/morrow-glow/site -e PYTHONDONTWRITEBYTECODE=1 -e DAGSTER_HOME=/tmp/home \
    -e DAGSTER_DG_UPDATE_CHECK_ENABLED=false -e DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false -e DO_NOT_TRACK=1 \
    -e MG_INGESTION_DIR=/opt/morrow-glow/ingestion -e MG_DOUBLE="$double" \
    --entrypoint sh "$image" -c "$1"
}

# The set-up of scripts/entry.sh without the secrets, ending before `dg`;
# it runs inside the container, so nothing in it expands here.
# shellcheck disable=SC2016
prepare='set -e
mkdir -p /tmp/home /tmp/d/dbt /tmp/p
printf "telemetry:\n  enabled: false\n" >/tmp/home/dagster.yaml
cp -R /opt/morrow-glow/dagster/pyproject.toml /opt/morrow-glow/dagster/src /tmp/d/
cd /opt/morrow-glow/dbt
cp -R dbt_project.yml catalogs.yml macros models data-tests /tmp/d/dbt/
if [ "$MG_DOUBLE" = yes ]; then
  for f in /tmp/d/dbt/models/*/*.sql; do cp "$f" "$(dirname "$f")/copy_$(basename "$f")"; done
fi
sed "s/@MG_[A-Z_]*@/unused/" profiles.yml.in >/tmp/p/profiles.yml
export DBT_PROFILES_DIR=/tmp/p MG_DBT_PROJECT_DIR=/tmp/d/dbt MG_DBT_EXECUTABLE=/opt/morrow-glow/dagster/scripts/dbt
export PYTHONPATH=/tmp/d/src:$PYTHONPATH
cd /tmp/d
ms() { python3 -c "import time; print(int(time.time() * 1000))"; }'
parse='python3 -s -c "import sys; sys.argv[0] = \"dg\"; from dagster_dg_cli.cli import main; main()" utils refresh-defs-state >/tmp/parse.log 2>&1 || { cat /tmp/parse.log; exit 1; }'
load='python3 -s -c "
import time
start = time.time()
import mg_dagster.definitions as module
defs = module.defs()
repo = defs.get_repository_def()
job = repo.get_job(\"retail_daily\")
graph = repo.asset_graph
print(\"nodes\", len(graph.get_all_asset_keys()), \"checks\", len(graph.asset_check_keys))
print(\"load_ms\", int((time.time() - start) * 1000))
"'

median() { sort -n | awk '{ v[NR] = $1 } END { print v[int((NR + 1) / 2)] }'; }
now() { python3 -c 'import time; print(int(time.time() * 1000))'; }

container=""
imports=""
parses=""
loads=""
i=0
while [ "$i" -lt "$rounds" ]; do
  i=$((i + 1))
  t0=$(now); run true; t1=$(now)
  container="$container $((t1 - t0))"
  t0=$(now); run 'python3 -s -c "import dagster, dagster_dbt"'; t1=$(now)
  imports="$imports $((t1 - t0))"
  out=$(run "$prepare
t0=\$(ms); $parse; t1=\$(ms); echo parse_ms \$((t1 - t0))
$load")
  parses="$parses $(echo "$out" | sed -n 's/^parse_ms //p')"
  loads="$loads $(echo "$out" | sed -n 's/^load_ms //p')"
  counts=$(echo "$out" | sed -n 's/^nodes //p')
done
echo "models doubled: $double; assets and checks: $counts"
echo "container start and stop, ms (median of $rounds): $(echo "$container" | tr ' ' '\n' | grep . | median)"
echo "container + dagster and dagster-dbt imports, ms: $(echo "$imports" | tr ' ' '\n' | grep . | median)"
echo "dbt parse (refresh-defs-state), ms: $(echo "$parses" | tr ' ' '\n' | grep . | median)"
echo "definitions load from the manifest, ms: $(echo "$loads" | tr ' ' '\n' | grep . | median)"
