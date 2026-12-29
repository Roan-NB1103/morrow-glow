# 2026-12-29: E2a part 2, the Docker API filter as a running proxy

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/142 (draft)
- Summary: `morrow-glow-docker-gate`, the command that applies the rules of #141: it listens on its own Unix socket, forwards only allowed calls to Docker and logs each decision. A create chooses its environment's policy by label; calls on a container are allowed only for one the gate created, or whose labels and image match a policy. New crates: `want` and `try-lock` (MIT), through hyper's client feature; hyper itself was already in the tree.
- Evidence: `crates/docker-gate/tests/docker/run.sh` on a real Docker daemon, 26 checks pass; `cargo test -p morrow-glow-docker-gate` 7 pass; clippy, cargo-deny pass.
- Finding (measured): a local volume created with `o=bind,noexec` stays executable inside the container; `noexec` holds only on tmpfs. Recorded in ADR-0021 as a known limit.
- Not in this PR: the Compose service and the daemon's use of it (E2b).
- Waits on the founder: review; the two new crates; what to do about writable volumes.
