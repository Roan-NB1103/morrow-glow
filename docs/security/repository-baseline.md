# Repository security baseline (Phase P)

What is enforced in this repository, how pinned tools are refreshed, and the GitHub settings the founder applies by hand. Agents must not change repository settings (`AGENTS.md` rule 11).

> **Workflow files:** the agent's GitHub App has no permission to create files under `.github/workflows/`, so agents stage workflow changes under `.github/workflows-pending/` and the founder moves them in the GitHub web UI (open the file → Edit → change the path → commit). The founder moved `ci.yml` this way on 2026-12-10 (df61402); confirmation of its first green run on GitHub is pending.

## Enforced in the repository

| Control | Where | Verified |
|---|---|---|
| Secret scan of full history on every PR and push to `main` | `.github/workflows/ci.yml` (gitleaks) | Locally 2026-12-10: clean tree passes; a planted fake key fails |
| Secret scan of staged changes before commit | `.pre-commit-config.yaml` (gitleaks) | Locally 2026-12-10 |
| Workflow lint | actionlint in CI and pre-commit | Locally 2026-12-10: injection pattern detected |
| Workflow security audit | zizmor (offline, auditor persona) in CI and pre-commit | Locally 2026-12-10: dangerous trigger, template injection, unpinned action detected |
| No third-party actions; plain-git checkout without persisted credentials | `ci.yml` | Static review; **file move and first GitHub run pending** |
| Least-privilege token (`permissions: {}` default, `contents: read` per job) | `ci.yml` | zizmor clean |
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

Refresh monthly or on a security advisory:

1. `docker pull <image>:<new-tag>` and record the digest with `docker image inspect --format '{{index .RepoDigests 0}}'`.
2. Check the upstream license has not changed (license watch).
3. Update the digest in **both** `ci.yml` and `.pre-commit-config.yaml`, and this table.
4. For zizmor: edit `.github/requirements-ci.in`, run `uv pip compile --generate-hashes --python-version 3.12 requirements-ci.in -o requirements-ci.txt` in `.github/`, and update the version in `.pre-commit-config.yaml`.
5. Run `pre-commit run --all-files` and the CI workflow.

## GitHub settings checklist (founder, by hand)

On **GitHub Free**, rulesets, branch protection, wikis, private vulnerability reporting, environment secrets and fork-approval settings are available only for **public** repositories (GitHub Docs, checked 2026-12-10). So the checklist has two parts: part A while the repository is still private, part B immediately after switching to public. On GitHub Pro, part B items other than private vulnerability reporting can be done before the switch.

### Part A — while private

**Account**
- [ ] Two-factor authentication with a passkey or security key; recovery codes stored offline.
- [ ] No classic personal access tokens; fine-grained tokens only, scoped and with expiry.
- [ ] Review installed GitHub Apps (including the Claude GitHub App) and limit them to the repositories they need.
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
