# 2026-12-30: main builds again (one `http1::TIMEOUT`)

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/157
- Summary: after #156 and #150 were both merged, `crates/control-plane/src/http1.rs` on `main` defined `TIMEOUT` twice (each branch added the same constant with its comment at a different line, so the merge kept both), and the Control Plane did not compile (`E0428`). This PR removes the second copy; the remaining one is unchanged.
- Why it reached `main`: the commit hooks and CI check documents and workflows, not Rust builds, and the trial merge before review was run with the branches in another order. A Rust build and test step in CI would have caught it; that is a workflow change, proposed separately for the founder.
- Evidence: `cargo test --workspace` (36 suites), `cargo clippy --workspace --all-targets -D warnings` and `cargo fmt --check` pass on this branch; on `main` the build fails with `E0428: the name TIMEOUT is defined multiple times`.
- Waits on the founder: review.
