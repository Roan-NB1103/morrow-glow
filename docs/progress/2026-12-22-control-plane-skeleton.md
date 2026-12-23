# Control Plane, part 1: the server and its dependencies

Date 2026-12-22 (JST). Draft PR from `claude/m4-control-plane`. M4, frame day 1 (roadmap "Re-plan 2026-12-22").

`crates/control-plane` (binary `morrow-glow-control-plane`, provisional name, D001): an Axum server that answers `GET /api/v1/health` and RFC 9457 problem details otherwise. Loopback only (D007): a `--listen` address that is not loopback is refused, and `serve` refuses a listener that is not on loopback. It exits on SIGTERM or Ctrl-C.

New dependencies for the founder's review: Axum 0.8.9 and Tokio 1.55.0 with 36 transitive crates, each in `deny.toml` with its parent and in `docs/dependencies/inventory.toml`. Exceptions: matchit is "MIT AND BSD-3-Clause" (allowed for that crate only); windows-link has two Windows-only versions (one skipped).

Next: the `Host` check (DNS rebinding), security headers and 405; then OpenAPI and the overview endpoint.

Evidence: `cargo test` (HTTP on 127.0.0.1: health, 404 problems; loopback-only parsing) and the whole workspace pass; clippy `-D warnings` and fmt clean; `tools/cargo-deny.sh` bans, licenses, sources ok; `tools/license_watch.py` 45 entries, no failure; no existing crate version changed in `Cargo.lock`; the binary refuses `0.0.0.0:8090` (exit 2) and exits 0 within 4 ms of SIGTERM.
