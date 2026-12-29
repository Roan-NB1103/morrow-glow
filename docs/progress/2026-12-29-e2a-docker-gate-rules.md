# 2026-12-29: E2a part 1, rules of the Docker API filter

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/141 (draft)
- Summary: a new library `crates/docker-gate` with the rules of the filter in front of the Docker API (ADR-0021 decision 16): which calls pass, and which container creates. Approved by the founder in the agent session on 2026-12-29: the filter checks the request body and refuses unknown fields; a create must also confine what runs inside (read-only root file system, `noexec` tmpfs, the environment's network only, memory and process limits). Recorded in ADR-0021.
- Evidence: `cargo test -p morrow-glow-docker-gate` (7 tests: every recorded docker-py 7.2.0 call allowed; 9 other API calls, 6 mount and 13 privilege cases, 12 confinement cases and 6 malformed routes refused); clippy with `-D warnings`. The request fixture was recorded against a fake socket, not a Docker daemon.
- Next: part 2, the proxy on a Unix socket, its Compose service and a test against a real Docker daemon; whether writable named volumes can take `noexec` is checked there.
- Deferred by the founder on 2026-12-29: comparing Polaris with lighter catalogs (memory settings, Lakekeeper) waits until later.
- Waits on the founder: review of this PR.
