#!/bin/sh
# The review environment in a GitHub Codespace (docs/preview/codespaces.md).
# Usage: .devcontainer/preview.sh setup          # once per codespace (postCreateCommand)
#        .devcontainer/preview.sh start          # at every start (postStartCommand)
#        .devcontainer/preview.sh switch BRANCH  # review another branch of this repository
#        .devcontainer/preview.sh status         # branch, services, UI address, disk, uptime
# setup:  uv (.devcontainer/requirements-tools.txt), credentials
#         (deployments/compose/scripts/init-secrets.sh), the
#         packages of the dbt runtime, Dagster and the ingestion, each checked
#         against its hashes and installed again only when its inputs change,
#         and the synthetic landing data (demo/generator/generator.toml).
# start:  the Playground, Bronze (ingest sync), Dagster; the first start of a
#         codespace or branch also launches one run of every asset.
# switch: refuses uncommitted changes and branches that change .devcontainer/
#         (those need a rebuild); otherwise deletes the stack's data, checks
#         the branch out, then runs setup and start.
# Each command writes its full output to data/local/preview/<command>.log and
# prints one line per step, then exits: output in a terminal resets the
# codespace's idle timeout and would keep it running.
# Also runs outside a codespace (Linux with Docker Engine and Compose), for tests.
set -eu
repo=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
state=$repo/data/local/preview
port=${MG_DAGSTER_PORT:-3000}
mkdir -p "$state"
cd "$repo"
# uv from .devcontainer/requirements-tools.txt (setup installs it).
PATH=$state/tools/bin:$PATH
export PATH

log=/dev/null
begin() {
  log=$state/$1.log
  printf '\n== %s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >>"$log"
}
# step TEXT COMMAND...: run COMMAND with its output in the log; one line on stdout.
step() {
  text=$1
  shift
  printf '%s ... ' "$text"
  if "$@" >>"$log" 2>&1; then
    echo ok
  else
    echo "failed (log: $log)"
    exit 1
  fi
}

compose() { deployments/compose/scripts/compose.sh "$@"; }

# install_set NAME SCRIPT TARGET INPUT...: run SCRIPT TARGET unless TARGET was
# installed from the same SCRIPT and INPUTs (sha256 recorded in the state directory).
install_set() {
  name=$1 script=$2 target=$3
  shift 3
  if [ ! -x "$script" ]; then
    echo "$name: not in this branch, skipped"
    return 0
  fi
  sum=$(cat "$script" "$@" | sha256sum | cut -d ' ' -f 1)
  if [ -d "$target" ] && [ "$(cat "$state/$name.sha256" 2>/dev/null)" = "$sum" ]; then
    echo "$name: unchanged"
    return 0
  fi
  rm -rf "$target" "$state/$name.sha256"
  "$script" "$target" || return 1
  echo "$sum" >"$state/$name.sha256"
}

wait_for_docker() {
  i=0
  until docker info >/dev/null 2>&1; do
    i=$((i + 1))
    if [ "$i" -gt 90 ]; then
      echo "the Docker daemon did not start within 180 s"
      return 1
    fi
    sleep 2
  done
}

# The run ID goes to the marker only once the run is queued.
launch_first_run() {
  demo/dagster/scripts/dagster.sh launch >"$state/first-run.tmp" && mv "$state/first-run.tmp" "$state/first-run"
}

# reset.sh reads compose.yaml only, so it cannot remove the dagster-data volume
# of demo/dagster/compose.dagster.yaml and reports it as left over. Take the
# whole stack down with that file first (its required paths only need values
# for `down`), then let reset.sh remove the rest and check that nothing is left.
delete_stack() {
  if [ -f demo/dagster/compose.dagster.yaml ]; then
    MG_DAGSTER_DIR=$repo/demo/dagster MG_DAGSTER_SITE=$repo/data/local/dagster-site \
      MG_DBT_DIR=$repo/demo/dbt MG_DBT_RUNTIME=$repo/data/local/dbt-runtime \
      compose -f "$repo/demo/dagster/compose.dagster.yaml" --profile dagster \
      down --volumes --remove-orphans || return 1
  fi
  deployments/compose/scripts/reset.sh --yes
}

ui_address() {
  if [ -n "${CODESPACE_NAME:-}" ] && [ -n "${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-}" ]; then
    echo "https://$CODESPACE_NAME-$port.$GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN (private: sign in to GitHub)"
  else
    echo "http://127.0.0.1:$port"
  fi
}

# The generator writes each file through mkstemp (mode 0600). The ingestion
# container runs as uid 10010 with landing mounted read-only, so it can read
# the files only once they are world-readable, as in demo/ingestion/tests/integration.sh.
# (Functions run by step are in an if, where set -e does not apply: chain with &&.)
generate_landing() {
  python3 demo/generator/generate.py generate \
    --config demo/generator/generator.toml --out data/local/landing &&
    chmod -R a+rX data/local/landing
}

setup() {
  step "uv (package installer)" install_set tools .devcontainer/install-tools.sh "$state/tools" \
    .devcontainer/requirements-tools.txt
  step "credentials" deployments/compose/scripts/init-secrets.sh
  step "dbt runtime" install_set dbt-runtime demo/dbt/scripts/install-runtime.sh data/local/dbt-runtime \
    demo/dbt/runtime/requirements.txt demo/dbt/runtime/libduckdb.sha256 demo/dbt/runtime/duckdb-extensions.sha256
  step "Dagster packages" install_set dagster-site demo/dagster/scripts/install-packages.sh data/local/dagster-site \
    demo/dagster/requirements.txt
  step "ingestion packages" install_set ingest-site demo/ingestion/scripts/install-packages.sh data/local/ingest-site \
    demo/ingestion/requirements.txt
  step "synthetic landing data" generate_landing
}

start() {
  step "Docker daemon" wait_for_docker
  step "Playground" compose up -d --wait
  step "lakehouse bootstrap" compose wait lakehouse-bootstrap
  step "Bronze (ingest sync)" demo/ingestion/scripts/ingest.sh sync
  step "Dagster" demo/dagster/scripts/dagster.sh up
  if [ ! -f "$state/first-run" ]; then
    step "first run of every asset" launch_first_run
  fi
  echo "Dagster UI: $(ui_address)"
}

switch() {
  branch=$1
  if ! git check-ref-format --branch "$branch" >/dev/null 2>&1; then
    echo "error: not a branch name: $branch" >&2
    exit 2
  fi
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "error: this checkout has uncommitted changes; commit or discard them first" >&2
    exit 1
  fi
  step "fetch $branch" git fetch --quiet origin "+refs/heads/$branch:refs/remotes/origin/$branch"
  if ! git diff --quiet HEAD "origin/$branch" -- .devcontainer; then
    echo "error: $branch changes .devcontainer/; rebuild the codespace instead" >&2
    echo "  (Command Palette: \"Codespaces: Rebuild Container\", or create a new codespace on $branch)" >&2
    exit 3
  fi
  step "delete the stack and its data" delete_stack
  rm -rf data/local/landing "$state/first-run"
  step "check out $branch" git checkout --quiet -B "$branch" "origin/$branch"
  setup
  start
}

status() {
  echo "branch:  $(git rev-parse --abbrev-ref HEAD) ($(git log -1 --format='%h %s'))"
  echo "uptime:  machine up since $(uptime -s 2>/dev/null || echo unknown)"
  if docker info >/dev/null 2>&1; then
    compose -f demo/dagster/compose.dagster.yaml --profile dagster ps -a \
      --format '{{.Service}}: {{.State}} {{.Health}}' 2>/dev/null | sed 's/^/service: /'
  else
    echo "docker:  not running"
  fi
  if code=$(curl -fsS -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/server_info" 2>/dev/null); then
    echo "UI:      $(ui_address), HTTP $code"
  else
    echo "UI:      not answering on 127.0.0.1:$port"
  fi
  echo "disk:    $(df -h "$repo" | awk 'NR == 2 { print $3 " used of " $2 }')"
}

case "${1:-}" in
  setup)
    begin setup
    setup
    ;;
  start)
    begin start
    start
    ;;
  switch)
    [ $# -eq 2 ] || { echo "usage: $0 switch BRANCH" >&2; exit 2; }
    begin switch "$2"
    switch "$2"
    ;;
  status)
    status
    ;;
  *)
    sed -n '2,5s/^# \{0,1\}//p' "$0" >&2
    exit 2
    ;;
esac
