#!/bin/sh
# Install the tools of .devcontainer/requirements-tools.txt into TARGET, each
# wheel checked against its hash. Usage: .devcontainer/install-tools.sh TARGET
set -eu
dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
target=$1
python3 -m pip install --quiet --disable-pip-version-check --target "$target" \
  --require-hashes --only-binary :all: --no-deps -r "$dir/requirements-tools.txt"
"$target/bin/uv" --version
