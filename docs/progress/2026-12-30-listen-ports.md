# 2026-12-30: the services listen on the ports of config/defaults.env

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/178
- Summary: `config/defaults.env` names the container ports of PostgreSQL, RustFS and Polaris (ADR-0022), but only their clients and health checks read them; the servers stayed on their images' defaults. With another value the stack did not start (RustFS unhealthy, measured).
  - Compose now passes the ports to the servers: `PGPORT`, `RUSTFS_ADDRESS`, `QUARKUS_HTTP_PORT`, `QUARKUS_MANAGEMENT_PORT`. The shipped values are the images' defaults, so nothing moves today.
  - A Polaris catalog keeps the S3 endpoint of its creation. The bootstrap now stops when it differs (drift), as it does for the region.
- Evidence: smoke test step 17 starts the stack with every port 100 higher; the services answer there and refuse the shipped ports.
- To change a port on a stack that holds data: reset it, or set the catalogs' endpoint through Polaris's management API (not tested).
- Follow-up: the demo's own files take the same values in their own PR.
- Rollback: revert; no stored data changes.
- Waits on the founder: review.
