# 2026-12-29: estimate to v1.0 and the development-approach record

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/145
- Summary: the founder asked for the whole plan before E2b part 2, with container count, idle and peak memory, availability and the recommended deployment, every candidate verified. `docs/plan/estimate.md` holds it; `docs/practices/development-approach.md` (and `.ja.md`) records the practices this session missed, starting with "estimate the whole before building a part".
- Founder decision recorded here (agent session, 2026-12-29): run logs and dbt and dlt artifacts go to one RustFS bucket per environment (option A). It is written into ADR-0021 by the PR that implements it.
- Evidence: `morrow-glow up` of `main` 6c6eb93 in a throwaway project, `docker stats` idle and through one `retail_daily` run (SUCCESS): 946 MiB idle, 1,864 MiB peak. Package counts from `uv pip install --target` and `uv pip compile` (Python 3.13, x86_64), `cargo tree` and `cargo metadata` in scratch crates against `Cargo.lock` and `deny.toml`, `npm install --package-lock-only` against `apps/web/package-lock.json`. Licenses from PyPI, crates.io, npm and the upstream license files; k3s, Keycloak, Trino and Compute Engine figures from their documents, read 2026-12-29.
- Waits on the founder: review; the v1.0 availability target; new licenses only if those components are adopted.
