# 2026-12-22: npm lockfile check

- **What:** `tools/npm_lockfile.py`, the npm counterpart of `tools/cargo-deny.sh`, ahead of the web app (`apps/web`, frame day 1). It checks a `package-lock.json` offline: registry source, sha512 integrity, license allow lists (shipped vs build-only) and install scripts, and that `.npmrc` turns install scripts off. Two pre-commit hooks: the check (when a web lockfile changes) and its self-test.
- **Evidence:** `python3 tools/npm_lockfile.py selftest`: ok. On the web app's lockfile (361 packages, 3 shipped: react, react-dom, scheduler): 0 findings. pre-commit passes.
- **Waiting on the founder:** the license lists. Shipped: MIT, Apache-2.0. Build and test tools only: also ISC, BSD-2/3-Clause, 0BSD, BlueOak-1.0.0, Python-2.0, CC0-1.0, CC-BY-4.0 (browser data in caniuse-lite) and MPL-2.0 (axe-core, lightningcss; file-level copyleft, never shipped).
- **PR:** see the pull request that adds this file.
