#!/bin/bash
# SessionStart hook for Claude Code cloud sessions (morrow-glow).
# 1. Starts the Docker daemon (installed in the cloud image, not started).
# 2. Installs the pre-commit git hook so every commit runs gitleaks,
#    actionlint and zizmor (.pre-commit-config.yaml).
# Runs only in cloud sessions: on a developer machine it does nothing, so it
# never starts a daemon or rewrites .git/hooks without the developer's consent.
set -euo pipefail

if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

cd "${CLAUDE_PROJECT_DIR:-.}"

# --- Docker daemon -----------------------------------------------------------
if command -v dockerd >/dev/null 2>&1 && ! docker info >/dev/null 2>&1; then
    # Remove pid files left by a previous container (their PIDs may be reused).
  for entry in /var/run/docker.pid:dockerd /var/run/docker/containerd/containerd.pid:containerd; do
    pid_file=${entry%:*} name=${entry##*:}
    if [ -f "$pid_file" ] && [ "$(cat "/proc/$(cat "$pid_file")/comm" 2>/dev/null)" != "$name" ]; then
      rm -f "$pid_file"
    fi
  done
  log=/tmp/dockerd.log
  # Detach so the daemon outlives this hook.
  setsid nohup dockerd >"$log" 2>&1 </dev/null &
  for _ in $(seq 1 30); do
    docker info >/dev/null 2>&1 && break
    sleep 1
  done
  if ! docker info >/dev/null 2>&1; then
    # Not fatal: sessions that do not need Docker still work. Commits will
    # fail in the gitleaks hook until Docker is up, which is the safe outcome.
    echo "session-start: dockerd did not become ready within 30s; see $log" >&2
  fi
fi

# --- pre-commit --------------------------------------------------------------
export PATH="$HOME/.local/bin:$PATH"
if ! command -v pre-commit >/dev/null 2>&1; then
  uv tool install pre-commit
fi

# Git hook script: cheap and idempotent, so (re)install every session.
pre-commit install --hook-type pre-commit >/dev/null

# Hook environments (zizmor via PyPI): only when the config or this script changed.
cache="${PRE_COMMIT_HOME:-$HOME/.cache/pre-commit}"
mkdir -p "$cache"
hashes="$cache/.session-start.sha256"
if ! sha256sum --check --status "$hashes" 2>/dev/null; then
  rm -f "$hashes"
  pre-commit install-hooks
  sha256sum .claude/hooks/session-start.sh .pre-commit-config.yaml > "$hashes" || rm -f "$hashes"
fi
