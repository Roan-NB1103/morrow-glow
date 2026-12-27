# CLAUDE.md

The project rules for agents live in `AGENTS.md` and are imported here so that every Claude Code session loads them.

@AGENTS.md

## Claude Code session notes

- **Start-up:** in cloud sessions, `.claude/hooks/session-start.sh` starts Docker and installs the pre-commit git hook. If `docker info` fails, read `/tmp/dockerd.log` and report; do not work around the hook.
- **Commits:** every commit runs gitleaks, actionlint and zizmor through pre-commit. Never bypass them (`--no-verify`, `SKIP=`, changing `core.hooksPath`); fix the finding or stop and report.
- **Permission rules:** `.claude/settings.json` denies pushes to `main`, force-pushes, tags, merges, repository-settings API calls and reads of secret files. They are a second line of defense, not a security boundary: do not look for ways around them. If a denied action seems necessary, stop and ask the founder.
- **GitHub API bodies:** pass PR and comment bodies from a file (`gh api ... -F body=@/path/to/file`). Deny patterns match words such as "merge" anywhere in a command line.
- **Workflow files:** the GitHub App cannot write under `.github/workflows/`. Put workflow changes in `.github/workflows-pending/` and list the move under "Human approval required".
- **Technology in use (verify versions in the lockfiles and `docs/dependencies/inventory.toml` before stating them):** Rust workspace (Control Plane on Axum, the `morrow-glow` CLI, connectors); web UI in Laravel Rust with Inertia, React and shadcn/ui; Dagster with dagster-dbt; dbt-oss 2 with DuckDB; dlt with PyIceberg; Apache Polaris (Iceberg REST) on PostgreSQL; RustFS (S3 API); Open Ontologies as a child process over stdio MCP. Code-level guide: `docs/architecture/` and `docs/knowledge/project.ttl` ("Read in order" in `AGENTS.md`).
- **Branches:** see "Delegation" in `AGENTS.md`.
