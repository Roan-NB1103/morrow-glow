#!/bin/sh
# Runs cargo-deny 0.22.3 with this repository's deny.toml.
#
#   tools/cargo-deny.sh                  offline checks: licenses bans sources
#   tools/cargo-deny.sh CHECK...         the given checks, e.g. advisories
#                                        (fetches the RustSec database)
#   tools/cargo-deny.sh --manifest-path apps/web/Cargo.toml [CHECK...]
#                                        the same for a project with its own
#                                        workspace and deny.toml (ADR-0017)
#
# If the pinned version is missing, it is put once into
# ${MG_CARGO_DENY_ROOT:-~/.cache/morrow-glow/cargo-deny-0.22.3}:
# on Linux x86_64 the release that the project publishes on GitHub, checked
# against the SHA-256 below; elsewhere built with `cargo install --locked` from
# crates.io (about three minutes). `--locked` uses the lockfile published with
# cargo-deny, so its own dependencies do not float. pre-commit's built-in Rust support runs `cargo install` without
# `--locked`, which is why this hook is a plain script.
set -eu

version=0.22.3
# Published next to the release, computed again on download 2027-01-02.
sum_linux_x86_64=f035cdae94653ba549241b4ef9e442b35649e9f7f5c1ee462381571763a9ff8c
root=${MG_CARGO_DENY_ROOT:-${XDG_CACHE_HOME:-$HOME/.cache}/morrow-glow/cargo-deny-$version}
bin=$root/bin/cargo-deny

cd "$(dirname "$0")/.."

# A project outside the core workspace is checked with the deny.toml next to
# its Cargo.toml.
project=
if [ "${1:-}" = "--manifest-path" ]; then
  [ $# -ge 2 ] || { echo "usage: $0 --manifest-path PATH [CHECK...]" >&2; exit 2; }
  project=$2
  shift 2
fi

if ! [ -x "$bin" ] || [ "$("$bin" --version 2>/dev/null)" != "cargo-deny $version" ]; then
  echo "cargo-deny $version not found; installing it into $root (once)" >&2
  if [ "$(uname -sm)" = "Linux x86_64" ]; then
    name=cargo-deny-$version-x86_64-unknown-linux-musl
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    curl -fsSL -o "$work/$name.tar.gz" "https://github.com/EmbarkStudios/cargo-deny/releases/download/$version/$name.tar.gz"
    echo "$sum_linux_x86_64  $work/$name.tar.gz" | sha256sum -c - >&2
    tar -xzf "$work/$name.tar.gz" -C "$work"
    mkdir -p "$root/bin"
    mv "$work/$name/cargo-deny" "$bin"
    rm -rf "$work"
  else
    cargo install cargo-deny --version "=$version" --locked --root "$root" --quiet
  fi
fi

if [ -n "$project" ]; then
  config=$(dirname "$project")/deny.toml
  if [ $# -eq 0 ]; then
    cargo fetch --locked --quiet --manifest-path "$project"
    exec "$bin" --offline --manifest-path "$project" --config "$config" check licenses bans sources
  fi
  exec "$bin" --manifest-path "$project" --config "$config" check "$@"
fi

if [ $# -eq 0 ]; then
  # License texts are read from the crate sources; make sure they are present.
  cargo fetch --locked --quiet
  exec "$bin" --offline check licenses bans sources
fi
exec "$bin" check "$@"
