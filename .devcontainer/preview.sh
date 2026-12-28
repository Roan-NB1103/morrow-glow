#!/bin/sh
# The review environment in a GitHub Codespace (docs/preview/codespaces.md):
# the product as users start it, with `morrow-glow up`, and its web UI on the
# codespace's private port 8000.
# Usage: .devcontainer/preview.sh setup          # once per codespace (postCreateCommand)
#        .devcontainer/preview.sh start          # at every start (postStartCommand)
#        .devcontainer/preview.sh token          # the access token to sign in with
#        .devcontainer/preview.sh switch BRANCH  # review another branch of this repository
#        .devcontainer/preview.sh status         # branch, parts, web UI address, disk, uptime
# setup:  the `morrow-glow` command, built from this checkout as one static
#         binary (control-plane/Dockerfile, target cli). It does not start
#         the stack: a new codespace runs postStartCommand (start) right after
#         postCreateCommand, and a second `up` in a row could replace the
#         containers under the first pipeline run (found 2026-12-26).
# start:  `morrow-glow up` (credentials once, the images, the synthetic demo
#         data, the stack); the first start of a codespace or branch also
#         launches one pipeline run, so that the screens have data.
# switch: refuses uncommitted changes and branches that change .devcontainer/
#         (those need a rebuild); otherwise deletes the stack and its data,
#         checks the branch out, then runs setup and start.
# Each command writes its full output to data/local/preview/<command>.log and
# prints one line per step, then exits: output in a terminal resets the
# codespace's idle timeout and would keep it running.
# Also runs outside a codespace (Linux with Docker Engine and Compose), for tests.
set -eu
repo=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
state=$repo/data/local/preview
port=${MG_WEB_PORT:-8000} # the CLI's default web UI port
mkdir -p "$state/bin"
cd "$repo"

# The codespace's forwarding host for the web UI's port, which the web UI
# then answers to besides loopback, and its https address, for which the
# session cookie is marked Secure (compose.control-plane.yaml, WEB_ALLOWED_HOSTS
# and APP_URL).
if [ -n "${CODESPACE_NAME:-}" ] && [ -n "${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-}" ]; then
  MG_WEB_ALLOWED_HOSTS=$CODESPACE_NAME-$port.$GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN
  MG_WEB_URL=https://$MG_WEB_ALLOWED_HOSTS
  export MG_WEB_ALLOWED_HOSTS MG_WEB_URL
fi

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

cli() { "$state/bin/morrow-glow" "$@"; }

# The Docker daemon of a codespace starts in well under a minute (estimated);
# three minutes leave room on a busy host.
DOCKER_START_TIMEOUT_SECONDS=180
DOCKER_POLL_SECONDS=2
wait_for_docker() {
  i=0
  until docker info >/dev/null 2>&1; do
    i=$((i + 1))
    if [ "$i" -gt "$((DOCKER_START_TIMEOUT_SECONDS / DOCKER_POLL_SECONDS))" ]; then
      echo "the Docker daemon did not start within $DOCKER_START_TIMEOUT_SECONDS s"
      return 1
    fi
    sleep "$DOCKER_POLL_SECONDS"
  done
}

# Docker's build cache makes this take seconds when apps/cli is unchanged.
build_cli() {
  set -- --file deployments/compose/control-plane/Dockerfile --target cli --output "type=local,dest=$state/bin"
  if [ -n "${MG_BUILD_CA_BUNDLE:-}" ]; then set -- "$@" --secret "id=ca_bundle,src=$MG_BUILD_CA_BUNDLE"; fi
  DOCKER_BUILDKIT=1 docker build --quiet "$@" "$repo" >/dev/null && cli --version
}

# The run ID goes to the marker only once the run is queued.
launch_first_run() {
  demo/dagster/scripts/dagster.sh launch >"$state/first-run.tmp" && mv "$state/first-run.tmp" "$state/first-run"
}

# The stack's containers and volumes (`morrow-glow down` keeps the volumes),
# and the generated demo data; the credentials stay.
delete_stack() {
  docker compose --project-name morrow-glow down --volumes --remove-orphans &&
    rm -rf data/local/landing "$state/first-run"
}

ui_address() {
  if [ -n "${MG_WEB_ALLOWED_HOSTS:-}" ]; then
    echo "https://$MG_WEB_ALLOWED_HOSTS (private: only you, signed in to GitHub)"
  else
    echo "http://127.0.0.1:$port"
  fi
}

setup() {
  step "Docker daemon" wait_for_docker
  step "morrow-glow command" build_cli
  echo "Next: start (postStartCommand runs it in a new codespace)."
}

start() {
  step "Docker daemon" wait_for_docker
  step "morrow-glow up (the first time builds the images, see the guide)" cli up
  if [ ! -f "$state/first-run" ]; then
    step "first pipeline run" launch_first_run
  fi
  echo "Web UI: $(ui_address)"
  echo "Sign in with the token that '.devcontainer/preview.sh token' prints."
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
  step "check out $branch" git checkout --quiet -B "$branch" "origin/$branch"
  setup
  start
}

status() {
  echo "branch:  $(git rev-parse --abbrev-ref HEAD) ($(git log -1 --format='%h %s'))"
  echo "uptime:  machine up since $(uptime -s 2>/dev/null || echo unknown)"
  if docker info >/dev/null 2>&1 && [ -x "$state/bin/morrow-glow" ]; then
    cli status 2>&1 | sed 's/^/parts:   /'
  else
    echo "docker:  not running, or setup has not run"
  fi
  echo "web UI:  $(ui_address)"
  echo "disk:    $(df -h "$repo" | awk 'NR == 2 { print $3 " used of " $2 }')" # df's line for the file system, after its header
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
  token)
    cli token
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
    sed -n '4,8s/^# \{0,1\}//p' "$0" >&2 # the Usage lines of the header
    exit 2
    ;;
esac
