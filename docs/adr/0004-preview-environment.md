# ADR-0004: Preview environment for hands-on review of agent PRs

- Status: Accepted (founder decision 2026-12-10); implementation planned for W6 (stage 1) and W7 (stage 2)
- Date: 2026-12-10
- Deciders: founder
- Related: D014, D013, `AGENTS.md` ("Delegation"), `ROADMAP_16_WEEKS.md` W2, W6 and W7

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
