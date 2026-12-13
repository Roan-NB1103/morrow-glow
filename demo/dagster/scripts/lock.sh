#!/bin/sh
# Re-compile requirements.txt (pinned versions with hashes of every wheel, for
# linux x86_64 and aarch64 with CPython 3.13, the containers' Python) from
# requirements.in. Run after changing requirements.in, review the diff and the
# licenses (README.md, "Dependencies"), then commit both.
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$dir"
uv pip compile --quiet --universal --generate-hashes --python-version 3.13 --only-binary :all: \
  --custom-compile-command "demo/dagster/scripts/lock.sh" \
  requirements.in -o requirements.txt
