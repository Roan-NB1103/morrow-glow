# 2026-12-30: the web check in CI (staged)

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/161
- Summary: `.github/workflows-pending/web.yml` runs `tools/web-check.sh` (format, lint, type check of `apps/web`) on every PR and push to `main`, hardened like `rust.yml`. Until now the check ran only in the commit hook, so a merge commit made on GitHub was never checked.
- Node.js: the runner image's own, no setup action. The ubuntu-24.04 image has 22.23.5 (runner-images readme, image 20261129.29.1, read in the previous session); `engines` asks for `^22.18.0`, and `engine-strict` fails the install when it is not met.
- Evidence: see the PR. Not run: the workflow itself on GitHub (it runs first after the move).
- Not covered: the Rust server in `apps/web` (its own workspace; neither `rust.yml` nor a commit hook runs its format, lint or tests), found on 2026-12-30, handled in its own PR.
- Waits on the founder: review, then move `web.yml` into `.github/workflows/`. `rust.yml` (staged since #57; `docs/status.md`, "Move the staged workflows") would have caught the build break after #150; move it only after `2026-12-30-web-rust-fmt.md` is on `main`, because its last step fails without that fix.
