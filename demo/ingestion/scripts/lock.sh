#!/bin/sh
# Re-compile requirements.txt (pinned versions with hashes of every wheel and
# sdist, for every platform) from requirements.in. Run after changing
# requirements.in, review the diff and the licenses (README.md), then commit both.
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$dir"
# orjson is left out: 3.13.0, its latest release, has four published
# vulnerabilities without a fix (PYSEC-2026-4403 to -4406). dlt then uses
# simplejson, and ingest.py and compose.ingest.yaml set DLT_USE_JSON=simplejson.
uv pip compile --quiet --universal --generate-hashes --python-version 3.11 \
  --no-emit-package orjson \
  --custom-compile-command "demo/ingestion/scripts/lock.sh" \
  requirements.in -o requirements.txt
