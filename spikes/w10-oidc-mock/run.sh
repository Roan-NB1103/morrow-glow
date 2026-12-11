#!/usr/bin/env bash
# ADR-0011 spike: Team mode sign-in against a mock identity provider.
# Needs the pinned Rust toolchain; the first build fetches crates from crates.io.
set -euo pipefail
cd "$(dirname "$0")"
cargo fmt --check
cargo clippy --all-targets --locked --quiet -- -D warnings
cargo test --locked --quiet
