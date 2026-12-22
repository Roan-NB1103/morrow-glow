# 2026-12-22: Control Plane container mode and health command

- **What:** `--container` lets the Control Plane bind the unspecified address (0.0.0.0 or [::]) inside a container, so Compose can publish the port on the host's 127.0.0.1 only, as for the Dagster webserver. Outside a container (no `/.dockerenv` or `/run/.containerenv`) it is refused with exit 2; any other non-loopback address stays refused, and `serve` checks the bound socket again. `health [ADDR]` asks a server on loopback for `/api/v1/health` and exits 0 or 1, for the Compose health check in an image without a shell or curl.
- **Founder decision 2026-12-22 (agent session):** option A, the Control Plane as a non-root Compose service with a read-only group for the run volumes; this is its first part.
- **Evidence:** `cargo test -p morrow-glow-control-plane` (http 7, store 3, overview 3), clippy, fmt. Binary: `--container` outside a container exits 2; `0.0.0.0` without it exits 2; `health` exits 0 against a running server and 1 against a closed port.
- **PR:** see the pull request that adds this file.
