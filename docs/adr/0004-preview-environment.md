# ADR-0004: Preview environment for hands-on review of agent PRs

- Status: Accepted (founder decision 2026-12-10); implementation planned for W6 (stage 1) and W7 (stage 2). Stage 2 amended 2026-12-13: GitHub Codespaces within the free quota instead of a VM ("Amendment 2026-12-13" below)
- Date: 2026-12-10
- Deciders: founder
- Related: D014, D013, `AGENTS.md` (3.2, "Delegation"), `ROADMAP_16_WEEKS.md` W2, W6 and W7

## Context

The founder wants to try each deliverable before reviewing its PR, from both a PC and a phone, signing in with a Google account. The platform's own defaults stay loopback-only, so a preview needs a separate, authenticated way in. Constraints: Phase P (portfolio, solo maintainer), no spending without founder approval, a public repository that can receive PRs from forks, agents never handle credentials.

Upstream facts (retrieved 2026-12-10):

- Cloudflare Pages: preview deployments are **public by default**. *Settings → General → Enable access policy* puts Cloudflare Access in front of preview deployments only, not the `<project>.pages.dev` domain or a custom domain; protecting `<project>.pages.dev` takes extra steps (Pages "Known issues"). Direct upload: `wrangler pages deploy <dir> --branch=<branch>` publishes a branch alias at `<branch>.<project>.pages.dev`; the CI token needs *Account → Cloudflare Pages → Edit*. Sources: developers.cloudflare.com/pages/configuration/preview-deployments/, /pages/platform/known-issues/, /pages/get-started/direct-upload/, /pages/how-to/use-direct-upload-with-continuous-integration/.
- Cloudflare Access: free for up to 50 users; Google can be the identity provider without Google Workspace (OAuth consent screen audience *External*, redirect URI `https://<team>.cloudflareaccess.com/cdn-cgi/access/callback`); who may enter is decided by the Access policy, for example one email address. Sources: cloudflare-docs `cloudflare-one/integrations/identity-providers/google.mdx`, `reference-architecture/architectures/sase.mdx`.
- GCP Always Free (official page, checked 2026-12-10): one non-preemptible e2-micro per month in us-west1, us-central1 or us-east1, 30 GB-months of standard persistent disk, 1 GB of egress from North America per month. External IPv4 addresses are billed beyond that (re-check the price before stage 2).

## Decision

Two stages.

**Stage 1 (no cost), from W6:** for each `claude/*` feature branch, CI builds static review artifacts (for example dbt docs, OpenAPI docs, screenshots, test reports, later a UI build on synthetic fixture data) and uploads them to Cloudflare Pages as a branch preview. Cloudflare Access protects every deployment of the project, previews and `<project>.pages.dev` alike, with Google sign-in and a policy that admits only the founder's account. No production deployment is made.

**Stage 2 (paid, around W7, only after explicit spending approval):** one VM runs the Compose stack for live review. Services stay bound to loopback on the VM; the only way in is an authenticated tunnel (Cloudflare Tunnel behind the same Access policy). No public ports. The VM is sized from the W2 resource measurements. First candidate: a GCP region in Tokyo using new-customer trial credit, then paid with a nightly stop. Not used: GCP Always Free e2-micro (1 GB RAM is too small for the stack, IPv4 is billed, 1 GB egress) and Oracle Always Free (Ampere capacity reduced in 2026 and idle instances can be reclaimed).

## Security controls (stage 1)

- The deploy workflow runs only on `push` to branches of this repository. Never `pull_request_target`, never `workflow_run`, never for fork PRs.
- Two jobs. The build job has no secrets and read-only contents permission; it runs the branch's code and uploads the static output as an artifact. The deploy job does not run repository code: it downloads the artifact and runs a pinned Wrangler (lockfile with integrity hashes).
- The deploy job uses a GitHub environment `preview` that holds `CLOUDFLARE_API_TOKEN` (Pages Edit for this account only) and `CLOUDFLARE_ACCOUNT_ID`, restricted to the founder's branches and `claude/*`.
- Previews contain synthetic data only; logs and screenshots are checked for secrets as in `GRAND_DESIGN.md` §9.
- The founder's email lives only in the Cloudflare Access policy, never in the repository.
- The workflow is written under `.github/workflows-pending/`; the founder moves it (agents cannot write `.github/workflows/`). It must pass actionlint, zizmor and gitleaks.

## Human steps (founder)

1. Create a Cloudflare account and a Zero Trust team on the free plan.
2. In the Google Cloud console, create an OAuth client (consent screen *External*, redirect URI above) and add it as the Google identity provider in Zero Trust.
3. Create a Pages project for direct upload; *Enable access policy*; also protect `<project>.pages.dev` (Known issues procedure); set the policy to allow only the founder's email.
4. Create an API token with *Account → Cloudflare Pages → Edit*; store it and the account ID as secrets of a GitHub environment `preview` with deployment branches restricted as above.
5. Move the staged workflow into `.github/workflows/` after review.

## Consequences

- The founder can open `https://<branch-alias>.<project>.pages.dev` on a PC or phone after Google sign-in, for every open feature branch at once.
- Stage 1 shows static output only; live services wait for stage 2.
- Adds a dependency on Cloudflare for review tooling only. Nothing in the product depends on it, and the artifacts are plain static files.
- Preview deployments accumulate; cleanup of merged or closed branches is a later task.
- Branch alias names are derived from branch names by Cloudflare; the exact normalization is checked when stage 1 is implemented.

## Validation plan

- Stage 1: a deployment for a test branch is reachable after Google sign-in with the founder's account; an anonymous request and a request from another Google account are refused, for both the branch alias and `<project>.pages.dev`; a fork PR does not trigger the deploy job; actionlint, zizmor and gitleaks pass on the workflow.
- Stage 2: no port on the VM is reachable from the internet (external scan); access works only through the tunnel after sign-in; cost estimate approved before creation.

## Replacement path

Any static host with authenticated previews (or a tunnel to a local machine) can replace Cloudflare Pages and Access; only the deploy job and the human setup change. Rollback: disable the workflow, revoke the API token, delete the Pages project and the Access application.

## Amendment 2026-12-13: stage 2 on GitHub Codespaces within the free quota

Founder decision in chat on 2026-12-13, recorded by [PR #49](https://github.com/Roan-NB1103/morrow-glow/pull/49); it takes effect when that PR is merged. The founder asked to keep the review environment free, or as cheap as possible, while the project's end point and duration are open, to expect use from v0.1.0 until v1.0.0, and to stop the environment automatically and watch it from the agent's scheduled runs. The comparison of options is in [`docs/preview/stage-2-plan.md`](../preview/stage-2-plan.md), "Free and minimal options first".

Upstream facts (docs.github.com, read 2026-12-13): a personal account's free quota is 120 core-hours and 15 GB-months of storage a month (60 hours on the smallest machine, 2 cores, 8 GB memory, 32 GB disk); without a payment method on the account, use is blocked when the quota is spent. A codespace stops after an idle timeout (default 30 minutes, 5 to 240), and has a maximum lifetime of 12 hours whatever the timeout. Stopped codespaces are deleted after a retention period (default and maximum 30 days). A forwarded port is private by default: only the codespace's owner reaches it, after GitHub sign-in. Each codespace runs on its own VM with inbound connections blocked, and receives a `GITHUB_TOKEN` with read and write access to the repository.

**Decision.** Stage 2 is one codespace of this repository on the 2-core machine, configured by `.devcontainer/` (guide: [`docs/preview/codespaces.md`](../preview/codespaces.md)):

- A digest-pinned Python 3.13 image and the digest-pinned docker-in-docker feature, so the Compose stack runs inside the codespace; uv from a hash-pinned requirements file.
- `.devcontainer/preview.sh`: `setup` once per codespace (packages checked against their hashes, generated credentials, synthetic data), `start` at every start (stack, Bronze, Dagster, and one run of every asset the first time), `switch BRANCH` to review another branch of this repository in the same codespace, `status`. Output goes to log files only, because terminal output resets the idle timer.
- The only forwarded port is the read-only Dagster UI (3000), private. Other ports are not forwarded automatically.
- One codespace is reused for all reviews; it is rebuilt only when `.devcontainer/` changes.
- Automatic stops in three layers: GitHub's idle timeout, GitHub's 12-hour maximum, and a watchdog workflow (`.github/workflows-pending/codespaces-watchdog.yml`) that stops any codespace of this repository running longer than 180 minutes, every 30 minutes, and lists all of them in its job summary. It never deletes.
- After the founder enables the watchdog, each scheduled agent run reads its latest job log and reports it, with a notification when it stopped a codespace or failed.
- The VM of the stage-2 plan stays the option for when the free quota no longer suffices; it then needs spending approval as before.

**Changes to stage 2's controls.**

- Way in: GitHub sign-in on a private forwarded port instead of Google sign-in through Cloudflare Access. D014 in `docs/decisions.md` names Google sign-in; amending its text is the founder's.
- The codespace's token can write to the repository, and the checked-out branch's code runs next to it. Codespaces are created only on branches of this repository, never for pull requests from forks; `switch` fetches branches of this repository only. The token is not passed to the stack's containers (verified, below). Branch protection on `main` is what keeps that token from changing `main`.
- A port must never be made public (anyone with the URL could open it); a restart makes it private again.
- `.devcontainer/` runs automatically in the founder's codespace: it is listed in `CODEOWNERS`, and every PR that changes it lists the change under "Human approval required".
- If the founder's account has a payment method (for example for another GitHub product), the Codespaces budget is set to 0 USD, so the quota still ends use instead of billing.
- The watchdog's token is fine-grained, for this repository only, with "Codespaces" read and "Codespaces lifecycle admin" read and write, and is stored in a GitHub environment `codespaces-watchdog` that only `main` can use. The agent never handles it.

**Consequences.** No cost and no Cloudflare account or domain for stage 2 now. One codespace takes about 8 GB of storage (measured parts below), within the 15 GB-month quota if only one exists; the custom image counts toward storage, the default image would not. The 2-core machine gives 60 hours a month; a 4-core machine would halve that, so resource needs are re-measured at each milestone gate. Use from a phone browser is not verified.

**Validation.**

- Done by the agent (2026-12-13, without a codespace: the pinned image run with the host's Docker Engine, as uid 1000, with a canary token): `setup` and `start` succeed and the first run of every asset ends in `SUCCESS`; the UI answers on port 3000; a restart starts the stack again without a second first run; `switch` to another branch deletes all three volumes, checks out the branch and starts it with a new run history; `switch` refuses a branch that changes `.devcontainer/` (exit 3) and an invalid name (exit 2) without touching anything; the canary token is in none of the stack's containers (nine, and ten once `main` with the Dagster daemon of #51 was merged in; the checks were repeated on that merge). The watchdog's script passes six tests against a fake `gh`. Not testable here: building the docker-in-docker feature (its package hosts are not reachable from the agent's environment) and anything of Codespaces itself.
- Founder ([H]): create the codespace once on the PR branch; setup and start finish; the UI opens after GitHub sign-in on a PC (and a phone); port 3000 is private and refused when signed out; the codespace stops after the idle timeout; the watchdog, once enabled, lists the codespace.

## Amendment 2026-12-25: the codespace runs the product

Since [ADR-0019](0019-one-product-one-command.md) users start the product with one command and see one web address. The codespace now does the same, so that the founder reviews what users get:

- `setup` builds the `morrow-glow` command from the checkout (a static binary from `control-plane/Dockerfile`, target `cli`; no Rust toolchain in the dev container) and runs `morrow-glow up`; `start` runs `morrow-glow up` again. The host-side package sets and `uv` are no longer installed (`install-tools.sh` and `requirements-tools.txt` removed).
- Only port 8000, the web UI, is forwarded, private as before; port 3000 and the Dagster UI are no longer forwarded. The web UI answers to the codespace's forwarding host through `WEB_ALLOWED_HOSTS` (empty unless `preview.sh` sets it) and refuses any other non-loopback host as before.
- Sign-in is unchanged: the access token from `morrow-glow token`, printed in the codespace's own terminal.
- Cost: the first build takes about 30 minutes of the 2-core quota, and the build cache makes one codespace about 18 GB, more than the 15 GB-months if kept a whole month (`docs/preview/codespaces.md`, "Cost guards").

**Validation.** Done by the agent (2026-12-25, without a codespace): the image builds within 2 cores and 8 GB; `setup` with placeholder codespace variables starts the product and its first run, and the web UI accepts the forwarding host and refuses others. Founder ([H]): the first codespace on this branch; port 8000 opens after GitHub sign-in on a PC and is refused when signed out; signing in with the token works through the forwarded address.
