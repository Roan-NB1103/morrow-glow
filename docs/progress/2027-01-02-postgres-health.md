# PostgreSQL is healthy only when the real server answers

- PR: not opened yet
- Summary: on `main` (`d7f62ec`) the test `secure_playground_passes` of `doctor` failed once with "Connection refused". On its first start the PostgreSQL image runs a temporary server that answers on the Unix socket only; `pg_isready` without a host took it for the real one. The health checks of the test and of `compose.yaml` now ask over TCP. In the product the same race could fail a first `morrow-glow up`, because `polaris-db-setup` starts as soon as PostgreSQL is healthy.
- Evidence: with an initialization slowed by 8 s, the socket answered "accepting connections" the whole time and TCP only after it ended. The Docker tests of `doctor` passed five times in a row. `smoke-test.sh` passes (102 checks).
- Waits on the founder: the merge.
