# 2026-12-30: minimatch update in the web build tools

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/170
- Summary: `minimatch` 11.0.21 → 11.0.31 and its dependency `@isaacs/nonrecursive-glob-match` 1.1.9 → 1.1.14, in `apps/web/package-lock.json` only. `npm audit` began to report GHSA-p9q2-3w37-w9wr (moderate, denial of service through a crafted pattern, fixed in 11.0.25). Same license (BlueOak-1.0.0), no install script.
- Exposure: a development dependency (`shadcn` → `ts-morph`), used only when a developer adds a UI component; not in the web bundle.
- Evidence: see the PR.
- Waits on the founder: review.
