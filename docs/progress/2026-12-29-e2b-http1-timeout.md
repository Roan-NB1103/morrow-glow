# 2026-12-29: one timeout and the response headers in the Control Plane's HTTP client

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/156
- Summary: `crates/control-plane/src/http1.rs` applies one 15 s limit to each exchange, connection included (`http1::TIMEOUT`, a project choice now written down: the services behind it are on the same host and answer in well under a second when healthy), returns the response headers, and its errors print themselves. `runs.rs` drops its own copy of the limit and maps the errors in two lines. Split out of #150 (the object store reader needs the headers and the same limit) to keep each PR under 400 lines. The interface list (`interfaces.md`, IF-DAGSTER-GQL) states the limit; that change is the first commit.
- Behaviour change: none for the orchestrator calls (their 15 s already covered connect, send and read); the limit now lives in one place, and the object store reader (#150) gets the same one.
- Evidence: a unit test with a server that accepts and never answers ends in `Error::TimedOut` (limit shortened to 50 ms in the test); `cargo test -p morrow-glow-control-plane`, clippy and fmt pass.
- Waits on the founder: review.
