#!/usr/bin/env bash
# Web app checks for pre-commit: type check, lint (strict TypeScript, React
# hooks and accessibility rules) and unit tests (axe-core included). The
# locked dependencies are installed first (npm ci, install scripts off by
# apps/web/.npmrc) when node_modules is missing or older than the lockfile.
set -euo pipefail
cd "$(dirname "$0")/../apps/web"
if ! command -v npm > /dev/null; then
  echo "web-check: npm not found; install Node.js 22.12 or later" >&2
  exit 1
fi
if [ ! -f node_modules/.package-lock.json ] || [ package-lock.json -nt node_modules/.package-lock.json ]; then
  npm ci
fi
npm run -s typecheck
npm run -s lint
npm test -- --silent
