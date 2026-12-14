#!/bin/sh
# Runs cargo-deny 0.22.3 with this repository's deny.toml.
#
#   tools/cargo-deny.sh                  offline checks: licenses bans sources
#   tools/cargo-deny.sh CHECK...         the given checks, e.g. advisories
#                                        (fetches the RustSec database)
#
# If the pinned version is missing, it is built once with
# `cargo install --locked` from crates.io (about three minutes) into
# ${MG_CARGO_DENY_ROOT:-~/.cache/morrow-glow/cargo-deny-0.22.3}. `--locked`
# uses the lockfile published with cargo-deny, so its own dependencies do not
# float. pre-commit's built-in Rust support runs `cargo install` without
# `--locked`, which is why this hook is a plain script.
set -eu

version=0.22.3
root=${MG_CARGO_DENY_ROOT:-${XDG_CACHE_HOME:-$HOME/.cache}/morrow-glow/cargo-deny-$version}
bin=$root/bin/cargo-deny

cd "$(dirname "$0")/.."

if ! [ -x "$bin" ] || [ "$("$bin" --version 2>/dev/null)" != "cargo-deny $version" ]; then
  echo "cargo-deny $version not found; installing it into $root (cargo install --locked, once)" >&2
  cargo install cargo-deny --version "=$version" --locked --root "$root" --quiet
fi

if [ $# -eq 0 ]; then
  # License texts are read from the crate sources; make sure they are present.
  cargo fetch --locked --quiet
  exec "$bin" --offline check licenses bans sources
fi
exec "$bin" check "$@"
