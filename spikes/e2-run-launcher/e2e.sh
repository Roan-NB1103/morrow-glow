#!/bin/sh
# Spike (ADR-0021, E2): the same pipeline run, end to end, with today's run
# launcher (a new process in the long-running code location's container) and
# with Dagster's DockerRunLauncher (a new container per run, removed after).
#
# Usage: spikes/e2-run-launcher/e2e.sh current|current-fast|docker
#
# current-fast is current with the daemon's queue checked every second
# instead of Dagster's default 5 s (dequeue_interval_seconds): the warm
# session's best case.
#
# Starts its own Compose project as demo/dagster/tests/integration.sh does,
# launches retail_daily RUNS times one after the other (the first loads every
# batch; the rest find nothing new), and prints for each run, from Dagster's
# own event log: queued -> RUN_START, RUN_START -> first STEP_START, and the
# whole run. Then the memory of every container, idle. Removes the project,
# its volumes and its files at the end.
#
# docker mode is a measurement set-up, not a design: the daemon gets the
# Docker socket itself (no proxy), and the run containers get copies of the
# code location's secret files. Never use it outside a throwaway machine.
set -u
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
repo=$(CDPATH='' cd -- "$here/../.." && pwd)
mode=${1:?usage: e2e.sh current|current-fast|docker}
# shellcheck source=SCRIPTDIR/../../config/defaults.env
. "$repo/config/defaults.env"
runs=3 # one full load, then two runs with nothing new
project="mg-spike-$$"
work=$(mktemp -d)
compose_dir=$repo/deployments/compose
export COMPOSE_PROJECT_NAME="$project" MG_COMPOSE_SECRETS_DIR="$work/secrets" MG_LANDING_DIR="$work/landing"
export MG_RUSTFS_S3_PORT=19760 MG_DAGSTER_PORT=13060 # loopback ports that do not clash with a running stack

files="-f $repo/demo/ingestion/compose.ingest.yaml -f $repo/demo/dbt/compose.dbt.yaml -f $repo/demo/dagster/compose.dagster.yaml -f $repo/demo/dagster/compose.dagster.dev.yaml"
[ "$mode" != current ] && files="$files -f $work/compose.spike.yaml"
# shellcheck disable=SC2086 # $files is a list of options
dc() { "$compose_dir/scripts/compose.sh" --progress quiet $files "$@"; }

cleanup() {
  docker ps -aq --filter "label=morrow-glow.spike=$project" | xargs -r docker rm -f >/dev/null 2>&1
  dc --profile dbt --profile ingest --profile dagster --profile dagster-ui down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT

python3 "$repo/demo/generator/generate.py" generate --config "$repo/demo/generator/tests/small-cdc.toml" \
  --out "$MG_LANDING_DIR" >/dev/null
chmod -R a+rX "$work"
"$compose_dir/scripts/init-secrets.sh" >/dev/null

if [ "$mode" = current-fast ]; then
  mkdir -m 755 "$work/instance"
  sed 's/^    max_concurrent_runs: 1$/    max_concurrent_runs: 1\n    dequeue_interval_seconds: 1/' \
    "$repo/demo/dagster/instance/dagster.yaml" >"$work/instance/dagster.yaml"
  grep -q 'dequeue_interval_seconds: 1' "$work/instance/dagster.yaml" || { echo "error: queue setting not found" >&2; exit 1; }
  cat >"$work/compose.spike.yaml" <<YAML
services:
  dagster-daemon:
    environment:
      DAGSTER_HOME: /opt/spike/instance
    volumes:
      - $work/instance:/opt/spike/instance:ro
YAML
fi

if [ "$mode" = docker ]; then
  docker_gid=$(stat -c %g /var/run/docker.sock)
  mkdir -m 755 "$work/instance" "$work/run-secrets"
  # The daemon's instance: today's, plus the Docker run launcher.
  cp "$repo/demo/dagster/instance/dagster.yaml" "$work/instance/dagster.yaml"
  cat >>"$work/instance/dagster.yaml" <<YAML
run_launcher:
  module: dagster_docker
  class: DockerRunLauncher
  config:
    image: mg-spike-worker:local
    networks: [${project}_internal]
    env_vars:
      - HOME=/tmp
      - PYTHONPATH=/opt/morrow-glow/site
      - PYTHONDONTWRITEBYTECODE=1
      - DAGSTER_HOME=/opt/morrow-glow/dagster/instance
      - DAGSTER_DG_UPDATE_CHECK_ENABLED=false
      - MG_POLARIS_PRINCIPAL=mg_writer
      - MG_INGESTION_DIR=/opt/morrow-glow/ingestion
      - MG_INGEST_SITE_DIR=/opt/morrow-glow/ingest-site
      - MG_LANDING_DIR=/data/landing
      - MG_DLT_RUNS_DIR=/var/lib/mg-dlt-runs
      - DBT_TARGET_PATH=/var/lib/mg-dbt-runs
      - DBT_ENGINE_SEND_ANONYMOUS_USAGE_STATS=false
      - DO_NOT_TRACK=1
    container_kwargs:
      entrypoint: [/opt/morrow-glow/dagster/scripts/entry.sh]
      user: "${MG_DAGSTER_UID}:${MG_DAGSTER_GID}"
      group_add: ["${MG_INGEST_GID}"]
      tmpfs: {"/tmp": "size=512m,uid=${MG_DAGSTER_UID},gid=${MG_DAGSTER_GID},mode=0700"}
      cap_drop: [ALL]
      security_opt: ["no-new-privileges:true"]
      auto_remove: true
      labels: {"morrow-glow.spike": "${project}"}
      volumes:
        ${project}_dagster-data: {bind: /var/lib/dagster, mode: rw}
        ${project}_dbt-runs: {bind: /var/lib/mg-dbt-runs, mode: rw}
        ${project}_dlt-runs: {bind: /var/lib/mg-dlt-runs, mode: rw}
        ${MG_LANDING_DIR}: {bind: /data/landing, mode: ro}
        $work/run-secrets/polaris_writer_secret: {bind: /run/secrets/polaris_writer_secret, mode: ro}
        $work/run-secrets/rustfs_access_key: {bind: /run/secrets/rustfs_access_key, mode: ro}
        $work/run-secrets/rustfs_secret_key: {bind: /run/secrets/rustfs_secret_key, mode: ro}
YAML
  cat >"$work/compose.spike.yaml" <<YAML
services:
  dagster-code:
    image: mg-spike-worker:local
    command: ["python3", "-s", "-m", "dagster", "api", "grpc", "--host", "0.0.0.0", "--port", "${MG_DAGSTER_CODE_CONTAINER_PORT}",
      "--module-name", "mg_dagster.definitions", "--working-directory", "/tmp/dagster", "--location-name", "demo",
      "--use-python-environment-entry-point"]
  dagster-daemon:
    image: mg-spike-daemon:local
    group_add: ["$docker_gid"]
    environment:
      DAGSTER_HOME: /opt/spike/instance
    volumes:
      - $work/instance:/opt/spike/instance:ro
      - /var/run/docker.sock:/var/run/docker.sock
YAML
fi

start=$(date +%s)
if ! { dc up -d --wait --wait-timeout 240 >"$work/up.log" 2>&1 && dc wait lakehouse-bootstrap >>"$work/up.log" 2>&1 &&
  dc --profile dagster --profile dagster-ui up -d --wait --wait-timeout 300 dagster-webserver dagster-daemon >>"$work/up.log" 2>&1; }; then
  cat "$work/up.log"
  dc --profile dagster logs dagster-code dagster-daemon 2>&1 | tail -40
  exit 1
fi
echo "mode $mode: stack up in $(($(date +%s) - start)) s"
if [ "$mode" = docker ]; then
  for s in polaris_writer_secret rustfs_access_key rustfs_secret_key; do
    docker cp -q "$(dc ps -q dagster-code):/run/secrets/$s" "$work/run-secrets/$s"
  done
  chown "$MG_DAGSTER_UID:$MG_DAGSTER_GID" "$work/run-secrets"/* && chmod 0400 "$work/run-secrets"/*
fi

# Sums docker stats' "used / limit" column in MiB.
mib_sum() {
  awk '{ v = $1; u = substr(v, length(v) - 2); n = v + 0; if (u == "GiB") n *= 1024; if (u == "KiB") n /= 1024; s += n } END { printf "%d", s }'
}
# shellcheck disable=SC2046 # a list of IDs
echo "idle memory before any run: $(docker stats --no-stream --format '{{.MemUsage}}' $(dc ps -q) | mib_sum) MiB"
# shellcheck disable=SC2046
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' $(dc ps -q) | grep dagster | sed "s/$project-//" | sort

i=0
while [ "$i" -lt "$runs" ]; do
  i=$((i + 1))
  run_id=$(python3 -I -c 'import uuid; print(uuid.uuid4())')
  dc exec -T dagster-code python3 -s -m dagster job launch --job retail_daily \
    --workspace /opt/morrow-glow/dagster/workspace.yaml --run-id "$run_id" >"$work/launch.log" 2>&1 || { cat "$work/launch.log"; exit 1; }
  peak=0
  worker_peak=0
  while :; do
    # Memory of everything while the run is going: the run container shows up only in docker mode.
    # Memory of the project's containers and, in docker mode, of the run container.
    ids="$(dc ps -q) $(docker ps -q --filter "label=morrow-glow.spike=$project")"
    # shellcheck disable=SC2086 # $ids is a list of IDs
    used=$(docker stats --no-stream --format '{{.MemUsage}}' $ids | mib_sum)
    worker=0
    run_ids=$(docker ps -q --filter "label=morrow-glow.spike=$project")
    # shellcheck disable=SC2086 # with no ID, docker stats would list every container
    [ -n "$run_ids" ] && worker=$(docker stats --no-stream --format '{{.MemUsage}}' $run_ids 2>/dev/null | mib_sum)
    [ "$worker" -gt "$worker_peak" ] && worker_peak=$worker
    [ "$used" -gt "$peak" ] && peak=$used
    status=$(dc exec -T dagster-code python3 -s -c "
from dagster import DagsterInstance
r = DagsterInstance.get().get_run_by_id('$run_id')
print(r.status.value if r else 'NONE')")
    case "$status" in SUCCESS | FAILURE | CANCELED) break ;; esac
    sleep 2 # poll interval of this measurement
  done
  dc exec -T dagster-code python3 -s -c "
from dagster import DagsterInstance
logs = DagsterInstance.get().all_logs('$run_id')
first = {}
for e in logs:
    if e.dagster_event is None:
        continue
    first.setdefault(e.dagster_event.event_type_value, e.timestamp)
q, s, step, end = first.get('PIPELINE_ENQUEUED'), first.get('PIPELINE_START'), first.get('STEP_START'), first.get('PIPELINE_SUCCESS') or first.get('PIPELINE_FAILURE')
print(f'run $i $status: queued->start {s - q:.1f} s, start->first step {step - s:.1f} s, whole run {end - q:.1f} s, peak memory of all containers $peak MiB (run container $worker_peak MiB)')"
done
sleep 5 # let the last run container go
echo "idle memory per container:"
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' | grep "$project" | sed "s/$project-//" | sort
