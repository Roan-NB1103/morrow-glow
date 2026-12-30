#!/usr/bin/env bash
# Front-end checks of the web application (apps/web, ADR-0017) for pre-commit
# and the staged workflow web.yml:
# formatting, lint and type check (`vp check`). The locked packages are
# installed first (npm ci; install scripts off by apps/web/.npmrc) when
# node_modules is missing or older than the lockfile. The shared defaults
# module is rendered first, because the type check reads it (ADR-0022).
set -euo pipefail
cd "$(dirname "$0")/../apps/web"
if ! command -v npm > /dev/null; then
  echo "web-check: npm not found; install Node.js 22.18 or later" >&2
  exit 1
fi
if [ ! -f node_modules/.package-lock.json ] || [ package-lock.json -nt node_modules/.package-lock.json ]; then
  npm ci --no-audit --no-fund
fi
node scripts/defaults.ts
npx --no-install vp check
