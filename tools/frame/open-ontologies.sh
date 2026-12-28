#!/usr/bin/env bash
# Builds the pinned Open Ontologies (ADR-0003) from source and prints the
# binary's path. The Control Plane starts it as a child process over stdio
# for the Ontology screen (`--open-ontologies`).
#
#   tools/frame/open-ontologies.sh            # build once (about 20 min), then reuse
#
# Pinned: tag v2.2.0, commit below; the clone is checked against the commit
# and built with the upstream lockfile (--locked), default features only.
# The cache lives in ${XDG_CACHE_HOME:-~/.cache}/morrow-glow/.
set -euo pipefail

REPO=https://github.com/fabio-rovai/open-ontologies
TAG=v2.2.0
COMMIT=fa0a10f2f8bdbd0d1d1b0f8863907576abe2a24c

cache=${XDG_CACHE_HOME:-$HOME/.cache}/morrow-glow/open-ontologies-$COMMIT
binary=$cache/target/release/open-ontologies
if [[ -x $binary ]]; then
  echo "$binary"
  exit 0
fi

mkdir -p "$cache"
if [[ ! -d $cache/src/.git ]]; then
  rm -rf "$cache/src"
  git clone --quiet --depth 1 --branch "$TAG" "$REPO" "$cache/src" >&2
fi
actual=$(git -C "$cache/src" rev-parse HEAD)
if [[ $actual != "$COMMIT" ]]; then
  echo "error: tag $TAG is commit $actual, expected $COMMIT; not building" >&2
  exit 1
fi
echo "building Open Ontologies $TAG ($COMMIT); this takes about 20 minutes" >&2 # estimated
CARGO_TARGET_DIR=$cache/target cargo build --locked --release --bin open-ontologies \
  --manifest-path "$cache/src/Cargo.toml" >&2
echo "$binary"
