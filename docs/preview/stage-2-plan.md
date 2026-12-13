# Preview stage 2: plan and cost estimate

Plan for the live review environment of [ADR-0004](../adr/0004-preview-environment.md) stage 2: one VM that runs the Compose stack, reachable only through Cloudflare Tunnel behind the same Cloudflare Access policy as stage 1. **Nothing here has been created.** Creating it costs money and needs credentials, so every step below is the founder's ([H]); the agent wrote the plan and measured the stack.

- Status: proposal, 2026-12-13 (roadmap W7). Prices retrieved 2026-12-13; re-check them before creation.
- What it would run: the stack as of [PR #48](https://github.com/Roan-NB1103/morrow-glow/pull/48): the Playground (RustFS, PostgreSQL, Polaris), the dlt ingestion, dbt and Dagster with its read-only webserver.
- Revised 2026-12-13 at the founder's request: free and minimal options first (next section). The VM below stays the plan for when they no longer suffice.
- **Decided 2026-12-13:** the founder chose option 3, GitHub Codespaces within the free quota ([ADR-0004](../adr/0004-preview-environment.md), "Amendment 2026-12-13"; guide: [`codespaces.md`](codespaces.md)). Measured since: one codespace takes about 8 GB of storage, not 4–5 GB, because the dev container's own image (2.4 GB) and the package cache count too. The VM sections below are kept unchanged for when the quota no longer suffices; creating the VM still needs spending approval.

## Free and minimal options first

The founder asked to keep the review environment free, or as cheap as possible, while the project's end point and duration are not settled. The options below go from no cost to the VM of this plan. Quotas and prices were read on 2026-12-13 from the pages named; JPY at 159.2 JPY per USD (the ratio of Google's JPY and USD prices in "Monthly cost estimate"); before tax.

| # | Option | Cost | What can be reviewed | Sign-in | Limits | Checked |
|---|---|---|---|---|---|---|
| 1 | Stage 1 static previews: Cloudflare Pages behind Access (ADR-0004) | 0 | Static artifacts per branch: dbt docs, test reports, screenshots. No live stack | Google, through Access | The workflow waits on the founder (pinned artifact actions, staged workflow) | ADR-0004 only |
| 2 | The founder's own PC, local only | 0 (electricity) | The whole stack and the Dagster UI on `127.0.0.1` | None needed (loopback) | That PC only, no phone. About 1.3 GB of memory and 4.3 GB of disk measured (below). Docker Desktop is free for personal use and for businesses under 250 employees and 10 million USD revenue (docs.docker.com, "Docker Desktop license agreement") | The stack's tests pass on Linux amd64; not run on the founder's PC |
| 3 | GitHub Codespaces within a personal account's free quota | 0: 120 core-hours and 15 GB-months a month, that is 60 hours on the smallest machine (2 cores, 8 GB memory, 32 GB disk). Beyond it 0.18 USD an hour (2 cores) and 0.07 USD per GB-month | The whole stack and the Dagster UI through a forwarded port | GitHub: a forwarded port is private by default, visible only to the codespace's owner | With no payment method on the account, use is blocked when the quota is spent, so nothing can be billed. A codespace stops after 30 minutes idle (default). Pulled images and data count as storage while the codespace exists (about 4–5 GB here); the default dev container image does not. The codespace receives a GitHub token for the repository, so use reviewed branches | Quota, prices, machine sizes, port visibility and idle timeout: docs.github.com ("GitHub Codespaces billing", "What are GitHub Codespaces?", "Forwarding ports in your codespace", "Getting the most out of your included usage"). **Not run:** it needs a dev container configuration with Docker inside the codespace, which only the founder can try (the agent cannot create codespaces); use from a phone browser not checked |
| 4 | The founder's PC with Cloudflare Tunnel and Access | Tunnel and Access: 0 on the free plan (up to 50 Access users, ADR-0004). Plus a domain on Cloudflare: `.com` 11.17 USD a year to register and to renew at Cloudflare Registrar (pricing.registrar.cloudflare.com), about 1,780 JPY | The live stack from a PC and a phone, while the founder's PC is on | Google, through Access | A published application needs a hostname in a domain of the Cloudflare account (Cloudflare One docs, "Create a tunnel (dashboard)", step 2a). If D001's project domain is bought anyway, a subdomain of it costs nothing more. Without a domain, private routing to a CIDR needs the Cloudflare One Client on each device (not examined further) | Docs only |
| 5 | GCP new-customer trial, this plan | 0 within 300 USD for 90 days; no bill unless the account is upgraded | The live stack from a PC and a phone | Google, through Access | A payment card is needed to sign up. The resources stop when the trial ends. Needs the domain of row 4 too | Trial terms below; nothing created |
| 6 | GCP after the trial, only during review sessions | The VM only while it runs: `e2-standard-2` 13.69 JPY an hour (a 2-hour session about 27 JPY); its 30 GiB disk 621 JPY a month while it exists; NAT at most 234 JPY and egress about 111 JPY a month (assumptions below). Ten 2-hour sessions a month: about 1,240 JPY at most | As 5 | As 5 | Started and stopped by the founder (or the instance schedule) for each session | Computed from the SKU prices below |
| 7 | GCP on a daily schedule, as proposed below | `e2-standard-2`: 2,608 JPY a month at 4 hours a day, up to 10,958 JPY always on | As 5 | As 5 | | As below |

**Proposal:** while the end point and duration are open, use options 1 and 3. Both cost nothing, and option 3 gives the live UI without an account that can be billed. Keep the VM (rows 5 to 7) for when the free quota no longer suffices; the trial (row 5) then covers the first 90 days. Choosing Codespaces instead of a VM changes ADR-0004's stage 2 design, so it is the founder's decision. If chosen, the next step is a dev container configuration (pinned images and features, no secrets) that the founder tries once in a codespace.

**A cost this plan had left out:** the Cloudflare Tunnel hostname of rows 4 to 7 needs a domain on Cloudflare (row 4).

## Resource needs (measured)

The Dagster end-to-end test (`demo/dagster/tests/integration.sh` of #48), run once with the demo generator configuration (`demo/generator/generator.toml`: 28 days, 4,529 orders, 9,117 order lines) instead of the small one, with `docker stats --no-stream` sampled about every 2 s (85 samples over 192 s). Host: 4 vCPUs, 16 GiB, Docker Engine 29.9.3, linux/amd64. All 64 checks of the test passed in that run.

| Container | Peak memory | Peak CPU (100% = 1 core) | Note |
|---|---:|---:|---|
| `dagster-code` (runs `dbt build` in Dagster's run process) | 594 MiB | 200% | |
| `polaris` | 426 MiB | 285% (start-up) | `mem_limit` 1 GiB |
| ingestion run (dlt) | 313 MiB | 99% | one-shot |
| `dagster-webserver` | 147 MiB | 107% | |
| `polaris-bootstrap` | 140 MiB | 226% | one-shot, `mem_limit` 1 GiB |
| `rustfs` | 85 MiB | 26% | |
| `postgres` | 74 MiB | 48% | |
| **All containers at the same time** | **1,285 MiB** | **285%** | highest sample |

- A Dagster run of every asset took 14 s; the stack started in 35 s.
- Disk: images 3.2 GB (Polaris 1.17 GB, Polaris admin tool 0.85 GB, RustFS 0.50 GB, PostgreSQL 0.45 GB, Python 0.18 GB); installed Python packages 1.0 GB (Dagster 507 MB, ingestion 297 MB, dbt runtime 175 MB); data volumes 65 MB at the end of the run (PostgreSQL 50 MB, RustFS 9 MB, Dagster 5 MB).
- Limits: one run, one dataset; 2 s sampling can miss short peaks. Later milestones add the control plane, Open Ontologies, MetricFlow and the UI (M3–M4); re-measure before stage 2 serves them.

## Proposed VM

| Item | Proposal | Why |
|---|---|---|
| Region | Tokyo, `asia-northeast1` | ADR-0004 first candidate; close to the founder |
| Machine | `e2-standard-2`: 2 vCPUs, 8 GiB | Six times the measured peak memory, leaving room for M3–M4 components. `e2-medium` (1 vCPU billed, 2 shared, 4 GiB) holds today's stack with about 2.7 GiB left for the OS and growth; `e2-standard-4` is not needed for this data size |
| Disk | 30 GiB balanced persistent disk | 4.3 GB measured, plus the OS and a second set of images during an upgrade |
| Address | No external IP; outbound through Cloud NAT | No public address to scan or attack. Cloud NAT allows outbound connections only, which is all that `cloudflared`, image pulls and package updates need |
| Running hours | An instance schedule stops it every night; started on demand or by the schedule | Cost (table below) |

## Monthly cost estimate

List prices from Google's SKU catalogue (cloud.google.com/skus), Tokyo, on-demand, retrieved 2026-12-13 02:28 UTC in JPY and USD (publication 2026-12-13), before any tax:

| SKU | ID | JPY | USD |
|---|---|---:|---:|
| E2 Instance Core running in Japan | EAED-8A05-843B | 4.461946 per hour | 0.02802642 per hour |
| E2 Instance Ram running in Japan | CB4B-B875-93B4 | 0.595285 per GiB-hour | 0.00373911 per GiB-hour |
| Balanced PD Capacity in Japan | 6D8C-DF09-314D | 20.69665 per GiB-month | 0.13 per GiB-month |
| Networking Cloud Nat Gateway Uptime | 32E2-4EFC-EF9F | 0.222887 per hour | 0.0014 per hour |
| Networking Cloud Nat Data Processing | 015F-5732-FFF0 | 7.164225 per GiB | 0.045 per GiB |
| Network Internet Data Transfer Out from Japan to APAC | ABE7-A6A4-7E29 | 22.2887 per GiB (first 10 TiB) | 0.14 per GiB |

A machine type's price is its vCPUs times the core price plus its GiB times the RAM price (`e2-medium` is billed as 1 vCPU and 4 GiB). This matches the published Iowa prices of `e2-standard-2`, `e2-highmem-2` and `e2-medium` on the general-purpose pricing page (checked the same day); the Tokyo table on that page is not in its static HTML.

Assumptions: 30 GiB disk (billed also while the VM is stopped); NAT uptime counted for the whole month (upper bound); 5 GiB a month out through the tunnel and 5 GiB in (updates, images), both through NAT.

| Machine | Always on (730 h) | 16 h a day (480 h) | 4 h a day (120 h) | Stopped all month |
|---|---:|---:|---:|---:|
| `e2-medium` | 5,962 JPY (37 USD) | 4,251 JPY (27 USD) | 1,787 JPY (11 USD) | 621 JPY (3.90 USD) |
| **`e2-standard-2`** | 10,958 JPY (69 USD) | **7,535 JPY (47 USD)** | 2,608 JPY (16 USD) | 621 JPY (3.90 USD) |
| `e2-standard-4` | 20,949 JPY (132 USD) | 14,105 JPY (89 USD) | 4,251 JPY (27 USD) | 621 JPY (3.90 USD) |

Each total is VM hours plus disk (621 JPY), NAT (234 JPY) and egress (111 JPY).

**Free trial** (docs.cloud.google.com/free/docs/free-cloud-features, last updated 2026-12-10): a new Google Cloud customer gets a 300 USD credit for 90 days and is not billed. That covers stage 2 always on for the whole 90 days (about 207 USD). Eligible only if the account has never paid for Google Cloud, Maps or Firebase and never had the trial. During the trial quota increases and GPUs are not available (not needed). When the 90 days pass or the credit is spent, the resources stop; they are deleted unless the account is upgraded to a paid account within 30 days. **Upgrading is the spending decision**: from then on the table above applies.

Not included: snapshots (0.064 USD per GiB-month, SKU 8C30-3296-3468) if the founder wants disk backups; Cloudflare (Tunnel and Access on the free plan, up to 50 Access users, ADR-0004); the domain that the tunnel's hostname needs (about 1,780 JPY a year for a `.com`, see "Free and minimal options first", row 4).

## Network and access design

```text
founder's browser ──HTTPS──▶ Cloudflare Access (Google sign-in, founder only)
                                  │
                                  ▼ Cloudflare Tunnel (connection opened from the VM)
VM, no external IP ── cloudflared ──▶ 127.0.0.1:3000 (Dagster UI, read-only)
   └─ outbound only through Cloud NAT; no ingress firewall rule
```

- **Its own project and network.** A project only for the preview, with a custom VPC (`--subnet-mode=custom`) and one subnet in `asia-northeast1`. The default network is not used: it comes with ingress rules for SSH, RDP and ICMP from anywhere.
- **No ingress.** The VM has no external IP (`--no-address`). The VPC has no ingress allow rule. Administration uses IAP TCP forwarding (`gcloud compute ssh --tunnel-through-iap`), which needs an ingress rule for TCP 22 from `35.235.240.0/20` (IAP documentation, last updated 2026-12-10); the founder creates that rule for a session and deletes it afterwards.
- **No cloud credentials on the VM.** `--no-service-account --no-scopes`: nothing on the VM can call Google Cloud APIs. The instance schedule is run by the Compute Engine Service Agent, which needs `compute.instances.start` and `compute.instances.stop` (instance schedule documentation).
- **Shielded VM** (`--shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring`) and OS Login (`--metadata=enable-oslogin=TRUE`).
- **Services stay on loopback.** The Compose files bind every published port to `127.0.0.1`: RustFS S3 on 9000 (`deployments/compose/compose.yaml`) and the Dagster UI on 3000 (#48). The tunnel routes one hostname to `http://127.0.0.1:3000`. RustFS is not routed.
- **Secrets.** The stack's secrets are generated on the VM by `deployments/compose/scripts/init-secrets.sh` and never leave it. The tunnel token is a credential: the founder creates it in Cloudflare and writes it to a file on the VM readable only by root. It is not stored in the repository and not given to the agent.
- **Data:** synthetic only (`demo/generator`, CC0-1.0). No customer or personal data on the VM.
- **What Access protects.** The Dagster webserver has no authentication of its own and runs read-only (#48). Access is the only gate in front of it; a mistake in the Access policy would expose run history and logs of synthetic data, not credentials.
- **Cost guard.** A Cloud Billing budget on the preview project with e-mail alerts at 50%, 90% and 100% of the approved amount. A budget alerts; it does not stop spending. The instance schedule and the trial's end are what stop it.

## Setup steps ([H], founder)

Run by the founder after approving the amount. Flags checked against `gcloud` 570.0.0's help; **not run**. Placeholders in capitals.

```sh
# 1. Project, billing (free trial), budget: in the console, or
gcloud billing budgets create --billing-account=BILLING_ACCOUNT --display-name=mg-preview \
  --budget-amount=AMOUNTJPY --filter-projects=projects/PROJECT_ID \
  --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0

# 2. Network without ingress; outbound through Cloud NAT
gcloud compute networks create mg-preview --subnet-mode=custom
gcloud compute networks subnets create mg-preview-tokyo --network=mg-preview \
  --region=asia-northeast1 --range=10.10.0.0/24
gcloud compute routers create mg-preview --network=mg-preview --region=asia-northeast1
gcloud compute routers nats create mg-preview --router=mg-preview --region=asia-northeast1 \
  --auto-allocate-nat-external-ips --nat-all-subnet-ip-ranges

# 3. Nightly stop (times JST; give the Compute Engine Service Agent start/stop first)
gcloud compute resource-policies create instance-schedule mg-preview-nightly \
  --region=asia-northeast1 --timezone=Asia/Tokyo \
  --vm-start-schedule="45 7 * * *" --vm-stop-schedule="45 23 * * *"

# 4. The VM: no external IP, no service account, Shielded VM, OS Login
gcloud compute instances create mg-preview --zone=asia-northeast1-b \
  --machine-type=e2-standard-2 --subnet=mg-preview-tokyo --no-address \
  --no-service-account --no-scopes \
  --shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring \
  --metadata=enable-oslogin=TRUE \
  --image-family=IMAGE_FAMILY --image-project=IMAGE_PROJECT \
  --boot-disk-type=pd-balanced --boot-disk-size=30GB \
  --resource-policies=mg-preview-nightly

# 5. Administration session only: allow IAP, connect, then delete the rule
gcloud compute firewall-rules create mg-preview-iap-ssh --network=mg-preview \
  --direction=INGRESS --allow=tcp:22 --source-ranges=35.235.240.0/20
gcloud compute ssh mg-preview --zone=asia-northeast1-b --tunnel-through-iap
gcloud compute firewall-rules delete mg-preview-iap-ssh
```

On the VM: install Docker Engine and the Compose plugin from Docker's repository, clone the repository, install the packages from their recorded hashes, generate secrets and data, start the stack (README of each demo directory), then install `cloudflared` with the tunnel token. In Cloudflare: one tunnel with one public hostname to `http://127.0.0.1:3000`, and an Access application on that hostname with the stage 1 policy (the founder's Google account only).

Still to choose at setup: the OS image (a current Debian or Ubuntu LTS image), the start and stop times, and whether the schedule starts the VM or the founder starts it when needed (`gcloud compute instances start`).

## Acceptance checks for stage 2

From ADR-0004's validation plan, made concrete:

1. `gcloud compute instances describe mg-preview` shows no access config (no external IP); `gcloud compute firewall-rules list` shows no ingress allow rule for `mg-preview` outside an administration session.
2. An external port scan of the NAT's external address finds no open port (Cloud NAT is for outbound connections; the scan checks that nothing answers).
3. An anonymous browser and a different Google account are refused at the tunnel hostname; the founder's account reaches the Dagster UI, on a PC and a phone.
4. `demo/dagster/tests/integration.sh` passes on the VM (the stack fits the machine).
5. The VM is stopped after the scheduled stop time; the budget exists with its three thresholds.
6. The cost estimate above, re-checked on the day, is approved before creation.

## Teardown and rollback

Delete the instance (its disk goes with it), the instance schedule, the NAT and router, the subnet and network, and the firewall rule if any; delete the tunnel and the Access application in Cloudflare; then shut down the project. Nothing outside the preview project depends on it.

## Not chosen

- **An external IP with a deny-all firewall:** costs 0.005 USD an hour while in use (SKU C054-7F72-A02E) and gives the VM a public address that a later firewall change could open. Cloud NAT costs less (0.0014 USD an hour plus data) and keeps the VM unaddressable from the internet.
- **Spot VMs:** about 40% cheaper per hour (Spot E2 core 0.01682 USD against 0.02802642 USD) but can be stopped at any time; the review sessions are short, so this stays an option if the founder prefers price over availability.
- **GCP Always Free `e2-micro` and Oracle Always Free:** ruled out in ADR-0004.
- **AWS's free plan** for new customers (up to 200 USD of credits over 6 months; the account closes unless upgraded; aws.amazon.com/free, read 2026-12-13) is comparable to the GCP trial; this plan stays with GCP as ADR-0004 chose.
