# 2026-12-30: web packages updated (Vite Plus 1.12.0, es-toolkit 1.54.0)

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/163
- Summary: `npm audit` reported two packages with published fixes in `apps/web/package-lock.json`: the build tool Vite Plus (1.8.0 to 1.12.0, with its `vite` alias `@voidzero-dev/vite-plus-core` 8.3.8001 to 8.4.5000) and es-toolkit (1.52.0 to 1.54.0), which `@inertiajs/react` and `recharts` bring into the pages. Only these packages and what they require changed in the lock file; other pins stay.
- Checks of the update: licences are MIT, Apache-2.0 and BSD-3-Clause as before (`tools/npm_lockfile.py check`); no network connection during `vp build`, `vp check` and `tsc --noEmit` (`strace`, `docs/security/telemetry-inventory.md`); `engines` unchanged.
- Evidence: see the PR.
- Rollback: revert the commit; no source file changes.
- Waits on the founder: review.
