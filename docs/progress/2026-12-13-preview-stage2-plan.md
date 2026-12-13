# W7: preview stage 2 plan and cost estimate

- Date: 2026-12-13
- PR: [#49](https://github.com/Roan-NB1103/morrow-glow/pull/49) (draft), branch `claude/m2-preview-stage2-plan`, from `main` (independent; it refers to the Dagster stack of #48 but changes no code)
- Milestone: M2 (approved), roadmap W7, deliverable "preview stage 2 plan and cost estimate (ADR-0004; [H] spending approval and VM creation)"
- Decision record: [ADR-0004](../adr/0004-preview-environment.md) (accepted; stage 2 "sized from the resource measurements", "cost estimate approved before creation"). No new ADR: the plan follows ADR-0004; the spending decision is the founder's.

## Acceptance test

1. The VM size comes from a measurement of the current stack, not an assumption: peak memory and CPU per container and in total, disk for images, packages and data.
2. Every price has a source, an ID and a retrieval date, in JPY and USD; the monthly total is computed for several running patterns.
3. The design keeps ADR-0004's rules: no public port, access only through the tunnel after Google sign-in, no credential with the agent.
4. The setup is written as commands whose flags exist in the current `gcloud`, and nothing is created.
5. Acceptance checks and teardown for stage 2 are stated.

## Result

All five hold: [`docs/preview/stage-2-plan.md`](../preview/stage-2-plan.md).

- Measured: all containers together peak at 1,285 MiB and 285% CPU on the demo dataset (28 days, 4,529 orders); disk 4.3 GB (images 3.2 GB, packages 1.0 GB, data 65 MB).
- Proposed: `e2-standard-2` (2 vCPUs, 8 GiB) with 30 GiB balanced disk in Tokyo, no external IP, Cloud NAT for outbound, nightly stop.
- Cost: about **7,535 JPY (47 USD) a month** running 16 h a day, 10,958 JPY always on, 2,608 JPY at 4 h a day, 621 JPY stopped. The free trial (300 USD for 90 days, new customers only) covers the first 90 days always on.

### Revision, 2026-12-13 (founder request)

The founder asked to keep the review environment free or as cheap as possible while the project's end point and duration are open. The plan now starts with "Free and minimal options first": seven options from no cost (static previews; the founder's PC; GitHub Codespaces within the free quota) to the scheduled VM, each with its cost, sign-in, limits and what was checked. Proposal: static previews plus Codespaces now (both free, and a GitHub account without a payment method cannot be billed for Codespaces), the VM later. Found while revising: the tunnel's public hostname needs a domain on Cloudflare (about 1,780 JPY a year for a `.com`), which the first version had left out.

## Evidence

- Measurement: `demo/dagster/tests/integration.sh` of #48 at 2c0db7e, with `demo/generator/generator.toml` in place of `tests/small.toml` in an untracked copy, and `docker stats --no-stream` in a loop until the test ended: 85 samples over 192 s; the test printed 64 `ok` lines and no `not ok`. Volume sizes from `docker system df -v` every 20 samples.
- Prices: Google's SKU catalogue (cloud.google.com/skus) through Firecrawl's `cloudbilling-googleapis-com` catalogue provider, `cloud-pricing/search` with region `asia-northeast1` and `cloud-pricing/records_get` with currency JPY, 2026-12-13 02:24–02:28 UTC, publication 2026-12-13. Cross-check: the Iowa prices of `e2-standard-2` (0.06701142 USD), `e2-highmem-2` (0.09039966) and `e2-medium` (0.03350571) on cloud.google.com/products/compute/pricing/general-purpose equal cores times the core price plus GiB times the RAM price.
- Free trial: docs.cloud.google.com/free/docs/free-cloud-features (last updated 2026-12-10). IAP source range: docs.cloud.google.com/iap/docs/using-tcp-forwarding (last updated 2026-12-10). Instance schedules (service agent permissions, 15-minute tolerance, one schedule per VM): docs.cloud.google.com/compute/docs/instances/schedule-instance-start-stop (last updated 2026-12-10).
- Revision sources (read 2026-12-13): docs.github.com "GitHub Codespaces billing" (free quota 120 core-hours and 15 GB-months; 2-core 0.18 USD an hour; usage blocked at the quota without a payment method; default dev container image not counted as storage), "What are GitHub Codespaces?" (2 cores, 8 GB memory, 32 GB storage at the smallest), "Forwarding ports in your codespace" (private by default, visible only to the owner), "Getting the most out of your included usage" (30-minute idle timeout); Cloudflare One docs "Create a tunnel (dashboard)" (a published application selects a domain of the account) and "Published applications" (routed by a DNS record); pricing.registrar.cloudflare.com (`.com` 11.17 USD to register and renew); docs.docker.com "Docker Desktop license agreement"; aws.amazon.com/free (up to 200 USD over 6 months). Nothing was created or signed up for.
- `gcloud` 570.0.0: every flag in the plan's commands appears in the local `--help` of its command (`compute instances create`, `networks create`, `networks subnets create`, `routers create`, `routers nats create`, `resource-policies create instance-schedule`, `firewall-rules create`, `compute ssh`, `billing budgets create`). No command was run against Google Cloud.

## Not in this PR

- Creating anything: project, billing, budget, network, VM, tunnel or Access application ([H]).
- Installing the stack on a VM, and the stage 2 acceptance checks (after creation).
- Re-measurement for the M3–M4 components (control plane, Open Ontologies, MetricFlow, UI).

## Waiting on the founder

1. **Which option to use for live review (an ADR-0004 change if it is not the VM).** Recommendation since the revision: static previews (stage 1) and GitHub Codespaces within the free quota now, at no cost; the VM only when the quota no longer suffices, on the free trial first. If Codespaces is chosen, the agent writes a dev container configuration and the founder tries it once in a codespace.
2. **Spending approval ([H]),** only if the VM is chosen: machine and running hours (for example `e2-standard-2` per review session, about 1,240 JPY a month at most for ten 2-hour sessions after the trial), and a domain for the tunnel (D001).
3. The setup steps of the plan ([H]), if the VM is chosen: project and trial, budget, network, VM, tunnel token, Access application.
