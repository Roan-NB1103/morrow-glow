#!/bin/sh
# Builds the project's own images locally; Compose never pulls them.
# Usage: deployments/compose/scripts/images.sh [pipeline] [app]
#   pipeline       morrow-glow-pipeline:local (pipeline/Dockerfile): the code
#                  location's definitions, dbt, dlt and the generator with
#                  every package checked; and morrow-glow-dagster:local, its
#                  first layers alone, for the daemon and the webservers
#   app            morrow-glow:local (control-plane/Dockerfile): the Control
#                  Plane, the web UI and Open Ontologies
# With no argument, both. Docker's build cache makes a rebuild without
# changes take a few seconds.
# Environment: MG_BUILD_CA_BUNDLE, the CA bundle of a TLS-intercepting proxy,
# passed as a build secret; no image layer keeps it.
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
build() { # Dockerfile tag [build options]
  file=$1 tag=$2
  shift 2
  set -- --file "$file" --tag "$tag" "$@"
  if [ -n "${MG_BUILD_CA_BUNDLE:-}" ]; then set -- "$@" --secret "id=ca_bundle,src=$MG_BUILD_CA_BUNDLE"; fi
  DOCKER_BUILDKIT=1 docker build --quiet "$@" "$repo" >/dev/null
}
[ "$#" -gt 0 ] || set -- pipeline app
for image in "$@"; do
  case $image in
    pipeline)
      build "$dir/pipeline/Dockerfile" morrow-glow-dagster:local --target dagster
      build "$dir/pipeline/Dockerfile" morrow-glow-pipeline:local
      ;;
    app) build "$dir/control-plane/Dockerfile" morrow-glow:local ;;
    *) sed -n '3,8p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2 ;;
  esac
done
