# CLAUDE.md

The project rules for agents live in `AGENTS.md` and are imported here so that every Claude Code session loads them.

@AGENTS.md

## Claude Code session notes

- **Start-up:** in cloud sessions, `.claude/hooks/session-start.sh` starts Docker and installs the pre-commit git hook. If `docker info` fails, read `/tmp/dockerd.log` and report; do not work around the hook.
- **Commits:** every commit runs gitleaks, actionlint and zizmor through pre-commit. Never bypass them (`--no-verify`, `SKIP=`, changing `core.hooksPath`); fix the finding or stop and report.
- **Permission rules:** `.claude/settings.json` denies pushes to `main`, force-pushes, tags, merges, repository-settings API calls and reads of secret files. They are a second line of defense, not a security boundary: do not look for ways around them. If a denied action seems necessary, stop and ask the founder.
- **GitHub API bodies:** pass PR and comment bodies from a file (`gh api ... -F body=@/path/to/file`). Deny patterns match text anywhere in a command line, so a word in a title or body can stop a call (for example "protection" or "environments").
- **Workflow files:** the GitHub App cannot write under `.github/workflows/`. Put workflow changes in `.github/workflows-pending/` and list the move under "Human approval required".
- **Branches:** see `AGENTS.md` 3.2 and 3.5.
