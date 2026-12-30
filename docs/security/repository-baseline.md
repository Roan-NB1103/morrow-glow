# Repository security baseline (Phase P)

What is enforced in this repository, how pinned tools are refreshed, and the GitHub settings the founder applies by hand. Agents must not change repository settings (`AGENTS.md` section 2).

> **Workflow files:** the agent's GitHub App has no permission to create files under `.github/workflows/`, so agents stage workflow changes under `.github/workflows-pending/` and the founder moves them in the GitHub web UI (open the file → Edit → change the path → commit). The founder moved `ci.yml` this way on 2026-12-10 (df61402); confirmation of its first green run on GitHub is pending.

## Enforced in the repository

| Control | Where | Verified |
|---|---|---|
| Secret scan of full history on every PR and push to `main` | `.github/workflows/ci.yml` (gitleaks) | Locally 2026-12-10: clean tree passes; a planted fake key fails. On GitHub 2026-12-10: green on `main` (1e5880a) and PR #2 |
| Secret scan of staged changes before commit | `.pre-commit-config.yaml` (gitleaks) | Locally 2026-12-10 |
| Workflow lint | actionlint in CI and pre-commit | Locally 2026-12-10: injection pattern detected |
| Workflow security audit | zizmor (offline, auditor persona) in CI and pre-commit | Locally 2026-12-10: dangerous trigger, template injection, unpinned action detected |
| No third-party actions; plain-git checkout without persisted credentials | `ci.yml`, `rust.yml`, `web.yml` | Static review; `ci.yml` green on GitHub 2026-12-10 |
| Least-privilege token (`permissions: {}` default, `contents: read` per job) | `ci.yml` | zizmor clean |
| Rust formatting, lints (`-D warnings`) and tests on every PR and push to `main`; `--locked` | `.github/workflows-pending/rust.yml` (the founder moves it to `.github/workflows/`) | Locally 2026-12-10 in a fresh clone: passes; misformatting, `dbg!`, a failing test and a dependency added without a lockfile update each fail. First GitHub run pending |
| Web front-end formatting, lints and type check on every PR and push to `main`; packages from the lock file, install scripts off | `.github/workflows-pending/web.yml` (the founder moves it to `.github/workflows/`) | Locally 2026-12-30 without `node_modules`: `main` passes; a planted type error fails. First GitHub run pending |
| No unsafe Rust | `Cargo.toml` (`unsafe_code = "forbid"`) | Locally 2026-12-10: an `unsafe` block fails the build |
| Hashed install of CI Python tools | `.github/requirements-ci.txt` (`--require-hashes`) | Locally 2026-12-10 |
| Ownership of agent/CI/security files | `.github/CODEOWNERS` | Takes effect with branch protection |
| Local secrets never committed | `.gitignore` | Static review |

The CI workflow runs on pull requests and pushes to `main`. It can also be started by hand on any branch (Actions → ci → Run workflow).

## Pinned tools

| Tool | Version | Pin | Pinned in |
|---|---|---|---|
| gitleaks | v8.30.1 (MIT) | `zricethezav/gitleaks@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f` | `ci.yml`, `.pre-commit-config.yaml` |
| actionlint | 1.7.12 (MIT) | `rhysd/actionlint@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667` | `ci.yml`, `.pre-commit-config.yaml` |
| zizmor | 1.33.1 (MIT) | hashes in `.github/requirements-ci.txt` (Dependabot); version in `.pre-commit-config.yaml` | both |
| Rust toolchain | 1.99.0 (MIT OR Apache-2.0) | `channel` in `rust-toolchain.toml`; rustup verifies the SHA-256 of each component | `rust-toolchain.toml` (CI and local) |

Refresh monthly or on a security advisory:

1. `docker pull <image>:<new-tag>` and record the digest with `docker image inspect --format '{{index .RepoDigests 0}}'`.
2. Check the upstream license has not changed (license watch).
3. Update the digest in **both** `ci.yml` and `.pre-commit-config.yaml`, and this table.
4. For zizmor: edit `.github/requirements-ci.in`, run `uv pip compile --generate-hashes --python-version 3.12 requirements-ci.in -o requirements-ci.txt` in `.github/`, and update the version in `.pre-commit-config.yaml`.
5. Run `pre-commit run --all-files` and the CI workflow.
6. For Rust: change `channel` in `rust-toolchain.toml` (and `rust-version` in `Cargo.toml` when raising the minimum), run the three cargo commands from `CONTRIBUTING.md`, then the `rust` workflow.

## Claude GitHub App permissions

The agent works through the Claude GitHub App. A GitHub App's permissions are set by its publisher; the installing account can only accept or decline a requested set as a whole and choose which repositories the app may access (GitHub Docs, checked 2026-12-10).

| Date | Permissions | Decision |
|---|---|---|
| In use | Metadata: read; Contents, Issues, Pull requests: read and write | Accepted at installation |
| 2026-12-10 request | Actions, Checks, Discussions, Repository creation, Webhooks, Workflows: read and write; Administration, Commit statuses, Dependabot alerts, Merge queues, organization Members: read | **Not accepted** (founder decision 2026-12-10) |

Why the 2026-12-10 request was not accepted:

- **Workflows: write** would let an agent change CI definitions. Workflows on same-repository branches run with repository secrets, and the `preview` environment secrets planned for W6 (ADR-0004) are scoped to `claude/*` branches, so a manipulated agent could read them. The design relies on agents not being able to write `.github/workflows/`.
- **Webhooks: write** would allow sending repository events to an arbitrary external URL (an exfiltration path).
- **Checks: write** would allow creating a successful check run with the name of the required check `Secrets scan and workflow audit`, defeating the ruleset.
- **Actions: write** would allow cancelling or re-running workflows and deleting run logs (audit evidence); **Repository creation: write** is not needed.
- The only missing capability the project needs is reading CI results, which does not justify the write permissions above.

Least-privilege plan for reading CI results, in order:

1. Until the repository is public: agents run the same pinned checks locally (`pre-commit run --all-files`), and the founder confirms the PR's Checks tab.
2. After the switch to public: CI results of a public repository are readable. **Verified 2026-12-10:** with the App's existing permissions, `GET /repos/Roan-NB1103/morrow-glow/commits/<sha>/check-runs` returns the results (`Secrets scan and workflow audit`: success on `main` at 1e5880a and on PR #2). Step 3 is not needed.
3. Only if that fails, and only with the founder's approval: a fine-grained personal access token limited to this repository with **Actions: read-only**, an expiry of about 90 days, stored as a secret of the cloud environment. (Fine-grained tokens cannot call the Checks API; Actions read covers workflow runs, jobs and logs.)

Re-evaluate if a later request asks only for read permissions, or if a needed feature cannot work without one of the declined permissions; record the outcome in this table.

## GitHub settings checklist (founder, by hand)

> **Status 2026-12-10:** the founder switched the repository to public and reported part B complete. The agent verified through the public API: visibility public, wikis off, discussions off, and the required check green on `main` and on PR #2. The agent cannot read rulesets, private vulnerability reporting or secret-scanning settings (its permission rules deny those API paths), so those rely on the founder's report. Part A account items were not confirmed item by item.

On **GitHub Free**, rulesets, branch protection, wikis, private vulnerability reporting, environment secrets and fork-approval settings are available only for **public** repositories (GitHub Docs, checked 2026-12-10). So the checklist has two parts: part A while the repository is still private, part B immediately after switching to public. On GitHub Pro, part B items other than private vulnerability reporting can be done before the switch.

### Part A — while private

**Account**
- [ ] Two-factor authentication with a passkey or security key; recovery codes stored offline.
- [ ] No classic personal access tokens; fine-grained tokens only, scoped and with expiry.
- [ ] Review installed GitHub Apps (including the Claude GitHub App) and limit them to the repositories they need ("Only select repositories"). Do not accept permission updates for the Claude GitHub App that are listed as not accepted in "Claude GitHub App permissions" below.
- [ ] Settings → Emails: "Keep my email addresses private" and "Block command line pushes that expose my email" on.

**Settings → General**
- [ ] Features: Discussions off (Phase P); Issues on. (The Wikis checkbox does not appear while the repository is private on GitHub Free; see part B.)
- [ ] Pull requests: "Automatically delete head branches" on.

**Settings → Actions → General**
- [ ] Actions permissions: allow only actions owned by this account (no third-party actions are used). If offered, require actions to be pinned to a full-length commit SHA.
- [ ] Workflow permissions: "Read repository contents and packages permissions"; "Allow GitHub Actions to create and approve pull requests" off.

**Settings → Code security**
- [ ] Dependabot alerts: on. Dependabot version updates use `.github/dependabot.yml`.

**Content**
- [x] `ci.yml` moved from `.github/workflows-pending/` to `.github/workflows/` (founder, df61402).
- [ ] CI has run green at least once on GitHub.
- [ ] README states only verified behavior; `docs/review/` resolutions reviewed.
- [ ] `git log` reviewed for anything that should not be public (commit messages, author identities). Checked 2026-12-10: the founder's commits use the GitHub `noreply` address; agent commits use `noreply@anthropic.com`.

**Switch**
- [ ] Settings → General → Danger Zone → Change repository visibility → Public.

### Part B — immediately after switching to public

**Settings → General**
- [ ] Features: Wikis off (the checkbox appears once the repository is public).

**Settings → Rules → Rulesets** (ruleset targeting the default branch `main`)
- [ ] Restrict deletions; block force pushes.
- [ ] Require a pull request before merging (required approvals: 0 while solo; raise in Phase O and enable "Require review from Code Owners").
- [ ] Require status checks to pass: `Secrets scan and workflow audit` (the check appears in the search once CI has run).
- [ ] After `rust.yml` has been moved and has run once: add `Rust fmt, clippy and tests` as a second required status check (source: GitHub Actions).
- [ ] After `web.yml` has been moved and has run once: add `Web front end (format, lint, type check)` as a required status check too.
- [ ] Leave "Require branches to be up to date before merging" off: parallel feature PRs would each need an update after every merge. CI runs again on `main` after each merge (`push: branches: [main]`), and agents merge `origin/main` into a branch when it conflicts (`AGENTS.md` "Delegation" step 5).
- [ ] Bypass list: empty (or repository admin for emergencies only).
- [ ] Second ruleset for tags `v*`: restrict creation, update and deletion to the repository admin.

**Settings → Actions → General**
- [ ] Fork pull request workflows: require approval for all external contributors.

**Settings → Code security**
- [ ] Private vulnerability reporting: on (required by `SECURITY.md`).
- [ ] Secret scanning and push protection: on.

**Later (W6, ADR-0004)**
- [ ] Settings → Environments → `preview` with deployment branches `claude/*` and the Cloudflare secrets.
