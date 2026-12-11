#!/bin/sh
# Re-compile requirements.txt (pinned versions with hashes of every wheel and
# sdist, for every platform) from requirements.in. Run after changing
# requirements.in, review the diff and the licenses (README.md), then commit both.
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$dir"
uv pip compile --quiet --universal --generate-hashes --python-version 3.11 \
  --custom-compile-command "demo/ingestion/scripts/lock.sh" \
  requirements.in -o requirements.txt
