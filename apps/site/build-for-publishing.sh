#!/bin/sh
# Builds the files to publish into dist/, on a machine without Rust such as
# Cloudflare's build machine (README.md, "Publish from Git").
set -eu
cd "$(dirname "$0")"
# Without it the pages would lose their canonical addresses and the sitemap.
: "${SITE_URL:?set SITE_URL to the address of the site, https://...}"
[ -n "${GA_MEASUREMENT_ID:-}" ] || echo "GA_MEASUREMENT_ID is not set: the site will have no analytics" >&2

if ! command -v rustup >/dev/null; then
  version=1.29.4
  # static.rust-lang.org's own checksum of this version, read 2027-01-02.
  sum=dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  curl -fsSL -o "$work/rustup-init" "https://static.rust-lang.org/rustup/archive/$version/x86_64-unknown-linux-gnu/rustup-init"
  echo "$sum  $work/rustup-init" | sha256sum -c -
  chmod +x "$work/rustup-init"
  # The compiler itself comes from rust-toolchain.toml.
  "$work/rustup-init" -y --no-modify-path --default-toolchain none
  PATH="${CARGO_HOME:-$HOME/.cargo}/bin:$PATH"
fi
rustup toolchain install --no-self-update

./fetch-mermaid.sh
# The application asks for a key; the exported files do not use it.
APP_KEY="base64:$(head -c 32 /dev/urandom | base64)"
export APP_KEY
rm -rf dist
cargo run --quiet --locked -- site:export dist
