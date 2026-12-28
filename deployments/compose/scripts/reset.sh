#!/bin/sh
# Reset the Playground: remove its containers, network and data volumes.
# Usage: scripts/reset.sh [--yes] [--secrets]
#   (no option)  dry run: list what would be removed and change nothing
#   --yes        remove it; ALL PostgreSQL, RustFS and Dagster data of this project is deleted
#   --secrets    also delete the generated secrets file, so that init-secrets.sh
#                creates new credentials (the data volumes always go with it,
#                because PostgreSQL keeps the password it was first created with)
# Only this Compose project is touched (COMPOSE_PROJECT_NAME or `name:` in compose.yaml),
# including what overlay files such as demo/dagster/compose.dagster.yaml added
# to it: everything carrying the project's label.
# Works without the secrets file. Exit 0 on success or after a dry run, 1 if
# anything is left over, 2 on a usage error.
set -eu

yes=0
secrets=0
for arg in "$@"; do
  case $arg in
    --yes) yes=1 ;;
    --secrets) secrets=1 ;;
    -h|--help) awk 'NR > 1 && !/^#/ { exit } NR > 1 { sub(/^# ?/, ""); print }' "$0"; exit 0 ;;
    *) echo "error: unknown argument $arg" >&2; exit 2 ;;
  esac
done

dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
env_file="${MG_COMPOSE_SECRETS_DIR:-$dir/secrets}/compose.env"
# `down` needs no secret values, so a missing secrets file is not an error here.
[ -f "$env_file" ] && compose_env=$env_file || compose_env=/dev/null
# Shared constants (ports, container user ids, ADR-0022) before the secrets, which win.
defaults="$dir/../../config/defaults.env"
dc() { docker compose --project-directory "$dir" --env-file "$defaults" --env-file "$compose_env" -f "$dir/compose.yaml" "$@"; }

project=$(dc config 2>/dev/null | sed -n 's/^name: //p' | head -n 1)
[ -n "$project" ] || { echo "error: cannot read the Compose project name" >&2; exit 2; }
label="label=com.docker.compose.project=$project"

# inventory: what of this project exists now, one "KIND NAME" per line.
inventory() {
  docker ps -a --filter "$label" --format 'container {{.Names}}'
  docker volume ls --filter "$label" --format 'volume {{.Name}}'
  docker network ls --filter "$label" --format 'network {{.Name}}'
  if [ "$secrets" -eq 1 ] && [ -f "$env_file" ]; then echo "secrets-file $env_file"; fi
}

found=$(inventory)
if [ -z "$found" ]; then
  echo "Nothing to remove for project $project."
  exit 0
fi
if [ "$yes" -eq 0 ]; then
  echo "Dry run for project $project. With --yes this removes:"
  printf '%s\n' "$found" | sed 's/^/  /'
  echo "Volumes hold all PostgreSQL, RustFS and Dagster data. Nothing was changed."
  exit 0
fi

dc down --volumes --remove-orphans
# `down` knows only compose.yaml: a volume or network that an overlay file
# created (dagster-data of the Dagster profile) stays. Remove what is left of
# this project by its label, containers first. A failure here shows up in the
# check below.
for c in $(docker ps -aq --filter "$label"); do docker rm -f "$c" >/dev/null || true; done
for v in $(docker volume ls -q --filter "$label"); do docker volume rm "$v" >/dev/null || true; done
for n in $(docker network ls -q --filter "$label"); do docker network rm "$n" >/dev/null || true; done
[ "$secrets" -eq 1 ] && rm -f "$env_file"
left=$(inventory)
if [ -n "$left" ]; then
  echo "error: not removed:" >&2
  printf '%s\n' "$left" | sed 's/^/  /' >&2
  exit 1
fi
echo "Removed:"
printf '%s\n' "$found" | sed 's/^/  /'
if [ "$secrets" -eq 1 ]; then
  echo "Next: scripts/init-secrets.sh, then scripts/compose.sh up -d --wait"
else
  echo "Next: scripts/compose.sh up -d --wait (same credentials, empty data)"
fi
