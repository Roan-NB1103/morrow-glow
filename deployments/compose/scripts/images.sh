#!/bin/sh
# Builds the project's own images locally; Compose never pulls them.
# Usage: deployments/compose/scripts/images.sh [--rebuild] [pipeline] [app] [ontology]
#   pipeline       morrow-glow-pipeline:local (pipeline/Dockerfile): the code
#                  location's definitions, dbt, dlt and the generator with
#                  every package checked; and morrow-glow-dagster:local, its
#                  first layers alone, for the daemon and the webservers
#   app            morrow-glow:local (control-plane/Dockerfile): the Control
#                  Plane and the web UI
#   ontology       not an image: the pinned Open Ontologies engine
#                  (ontology/Dockerfile) as a file in MG_ONTOLOGY_DIR, which
#                  the Control Plane uses as soon as it is there
# With nothing named, all three. An image keeps a checksum of the files it was
# built from as a label: while they are the same, it is not built again, even
# when Docker's build cache is gone. Otherwise Docker builds what changed.
#   --rebuild      build from the start, without Docker's layer cache
# Environment: MG_BUILD_CA_BUNDLE, the CA bundle of a TLS-intercepting proxy,
# passed as a build secret; no image layer keeps it. MG_BUILD_PROGRESS=plain
# prints the build's progress (`morrow-glow up` reads it). MG_ONTOLOGY_DIR,
# the engine's directory (default data/local/ontology).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
# Every value of config/defaults.env (ADR-0022) as a build argument; a
# Dockerfile declares with ARG the ones it uses.
defaults=$(sed -n 's/^\(MG_[A-Z0-9_]*=.*\)$/\1/p' "$repo/config/defaults.env")
label=morrow-glow.inputs
rebuild=
context=$repo
inputs() { # Dockerfile: checksum of it, its .dockerignore and every file that it lets in
  (
    cd "$repo"
    { printf '%s\n' "$1" "$1.dockerignore"
      sed -n 's/^!//p' "$1.dockerignore" | sed 's|/\*\*$||' | while read -r path; do
        find "$path" \( -name target -o -name node_modules -o -name tests -o -name __pycache__ -o -path apps/web/public/build \
          -o -path apps/web/resources/js/generated \) -prune -o -type f ! -name '*.pyc' -print
      done
    } | LC_ALL=C sort -u | tr '\n' '\0' | xargs -0 sha256sum | sha256sum | cut -d ' ' -f 1
  )
}
current() { # tag checksum: the image exists and was built from these files
  [ -z "$rebuild" ] && [ -n "$2" ] && [ "$(docker image inspect --format "{{index .Config.Labels \"$label\"}}" "$1" 2>/dev/null)" = "$2" ]
}
build() { # Dockerfile tag [build options]
  file=$1 tag=$2
  shift 2
  set -- --file "$file" --tag "$tag" "$@"
  for pair in $defaults; do set -- "$@" --build-arg "$pair"; done
  if [ -n "${MG_BUILD_CA_BUNDLE:-}" ]; then set -- "$@" --secret "id=ca_bundle,src=$MG_BUILD_CA_BUNDLE"; fi
  if [ -n "$rebuild" ]; then set -- "$@" --no-cache; fi
  if [ "${MG_BUILD_PROGRESS:-}" = plain ]; then
    DOCKER_BUILDKIT=1 docker build --progress=plain "$@" "$context" 2>&1
  else
    DOCKER_BUILDKIT=1 docker build --quiet "$@" "$context" >/dev/null
  fi
}
if [ "${1:-}" = --rebuild ]; then rebuild=1; shift; fi
[ "$#" -gt 0 ] || set -- pipeline app ontology
for image in "$@"; do
  case $image in
    pipeline)
      sum=$(inputs deployments/compose/pipeline/Dockerfile)
      if current morrow-glow-pipeline:local "$sum" && docker image inspect morrow-glow-dagster:local >/dev/null 2>&1; then
        echo "== morrow-glow-pipeline and morrow-glow-dagster: up to date"
      else
        echo "== morrow-glow-pipeline and morrow-glow-dagster: building"
        build "$dir/pipeline/Dockerfile" morrow-glow-dagster:local --target dagster
        # Once from the start is enough for the layers that both share.
        (rebuild=''; build "$dir/pipeline/Dockerfile" morrow-glow-pipeline:local --label "$label=$sum")
      fi
      ;;
    app)
      sum=$(inputs deployments/compose/control-plane/Dockerfile)
      if current morrow-glow:local "$sum"; then
        echo "== morrow-glow: up to date"
      else
        echo "== morrow-glow: building"
        build "$dir/control-plane/Dockerfile" morrow-glow:local --label "$label=$sum"
      fi
      ;;
    ontology)
      to=${MG_ONTOLOGY_DIR:-$repo/data/local/ontology}
      sum=$(sha256sum <"$dir/ontology/Dockerfile" | cut -d ' ' -f 1)
      if [ -z "$rebuild" ] && [ -f "$to/open-ontologies" ] && [ "$(cat "$to/inputs" 2>/dev/null)" = "$sum" ]; then
        echo "== open-ontologies: up to date"
      else
        echo "== open-ontologies: building"
        # The Control Plane's user reads both, whatever the umask.
        mkdir -p "$to/new"
        chmod 755 "$to"
        (context=$dir/ontology; build "$dir/ontology/Dockerfile" morrow-glow-ontology:local --target engine --output "type=local,dest=$to/new")
        chmod 755 "$to/new/open-ontologies"
        mv -f "$to/new/open-ontologies" "$to/open-ontologies"
        rmdir "$to/new"
        echo "$sum" >"$to/inputs"
      fi
      ;;
    *) sed -n '3,8p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2 ;; # the Usage lines of the header
  esac
done
