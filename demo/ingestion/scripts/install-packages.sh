#!/bin/sh
# Install the ingestion's Python packages for the container (CPython 3.13 on
# linux, the machine's architecture) into a directory that the container mounts
# read-only. Every file is checked against the hashes in requirements.txt.
# Usage: scripts/install-packages.sh [TARGET]   (default: data/local/ingest-site)
# Needs uv, or pip as a fallback (wheels only).
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo=$(CDPATH='' cd -- "$dir/../.." && pwd)
target=${1:-$repo/data/local/ingest-site}
case $(uname -m) in
  x86_64 | amd64) arch=x86_64 ;;
  aarch64 | arm64) arch=aarch64 ;;
  *) echo "error: unsupported architecture $(uname -m)" >&2; exit 2 ;;
esac
if [ -e "$target" ] && [ -n "$(ls -A "$target" 2>/dev/null)" ]; then
  echo "error: $target is not empty; remove it first" >&2
  exit 1
fi
mkdir -p "$target"
if command -v uv >/dev/null 2>&1; then
  uv pip install --quiet --target "$target" --python-platform "$arch-manylinux_2_28" --python-version 3.13 \
    --require-hashes --no-deps -r "$dir/requirements.txt"
else
  python3 -m pip install --quiet --target "$target" --platform "manylinux_2_28_$arch" --python-version 3.13 \
    --implementation cp --only-binary=:all: --require-hashes --no-deps -r "$dir/requirements.txt"
fi
chmod -R a+rX "$target"
echo "ok: packages installed in $target ($(du -sh "$target" | cut -f1))"
