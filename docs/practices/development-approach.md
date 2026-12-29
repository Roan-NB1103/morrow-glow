# Development approach: best practices

A living record of how this project plans and builds, written from what went wrong. Japanese version: [`development-approach.ja.md`](development-approach.ja.md); the two are kept in step in the same PR. Each entry says what to do, why, and the case that taught it. New entries go at the end of their section with the date they were learnt.

## 1. Estimate the whole before building a part

1. **Make the full estimate first, then the milestone.** Before work on a milestone starts, write down where the plan lands: every component, package, service, secret, volume and bucket it adds, with licenses; container count, idle and peak memory, image sizes, disk; the availability target and the recommended deployment. Keep it in [`docs/plan/estimate.md`](../plan/estimate.md) and update it in the PR that changes it. (2026-12-29: packages were proposed one at a time during the environments milestone, and the founder could not see how far the system would grow.)
2. **Say which release the estimate covers.** State the scope (v0.1.0 preview, v1.0) and what is outside it. A plan "to the end of the milestone" read as the whole plan. (2026-12-29)
3. **Non-functional requirements are part of the estimate.** Availability, recovery, the deployment target and resource limits are decided, or marked as open decisions, before the design that depends on them. (2026-12-29)
4. **A change to the estimate is a change request.** A component, package or service not in the estimate is proposed before it is implemented, with what it adds and why, and the estimate is updated in the same PR. (2026-12-29)
5. **Measure the whole product, not a part.** Baselines are taken on the stack users run (`morrow-glow up`), idle and under a run. A figure for three services was once used as the platform's memory. (2026-12-29)

6. **Fix the target machine and the profiles first, with a budget that a test measures.** Say on what hardware the product must run and split profiles where one machine cannot hold everything; a budget nobody measures is not one. (2026-12-29: v1.0 had mixed a playground for one computer with a production topology; ADR-0023 split them into Light and Full.)

## 2. Verify before using a fact as a reason

1. **Check external facts in primary sources first**: the vendor's documentation, the registry (PyPI, crates.io, npm), the license file. Record the URL and the date. A fact recalled from memory is not a reason. (2026-12-29: Docker practice was cited from memory; the noexec behaviour of volumes was assumed and was wrong.)
2. **"Not verified" is not an answer.** When a decision needs a fact, verify it before asking; if it cannot be verified in time, say how and when it will be (a spike, a measurement) rather than presenting a guess. (2026-12-29)
3. **Align with vendor practice first.** Before designing a mechanism, look at how established data-platform products do it, and say where the design differs and why. (2026-12-20)
4. **Label every number** as measured (with the command and date), taken from a document (with the link), or estimated (with the basis). (2026-12-25)

## 3. Prove that it works

1. **Show that a check fires.** A new check or hook is shown failing on a violation before it is trusted; a check that was never seen to fail may never run. (2026-12-29: a pre-commit hook's file pattern skipped Dockerfiles, #143.)
2. **Run the configuration before claiming it.** A Compose path, an entrypoint or a permission is exercised end to end; a silent success is not evidence. (2026-12-29: a relative mount created an empty directory and the setup job exited 0.)

## 4. Decisions

1. **Nothing is written as decided before the founder approves it.** Proposals are labelled as proposals; approvals are recorded with their date and source. (2026-12-28)
2. **A decision question carries its whole context**: what each term means, why the choice exists, each option's intent and impact, measured or estimated, and a recommendation. One decision per question. (2026-12-29)
3. **Judge "simple" across the whole system, before building.** Inventory what the repository already has, then compare the options at each level: the service ecosystem, the services, the workflows, the components and the scripts. Counting new dependencies is not enough: #148 first shipped a hand-written HTTP/1.1 parser as "no new crate" while hyper's client was already used by the Docker API filter in the same workspace. (2026-12-29)
4. **A reviewer is useful only when it tries to refute.** Give it the goal, the constraints and the proposal as claims to test, and ask per claim for supporting and refuting evidence with sources and a support rate. A review steered toward the expected answer is the author reviewing their own work. The first critical review of E2b part 2 found a missing network, a duplicated test set-up and four defects that the earlier, narrower review had not. (2026-12-29)
5. **The most reliable information is right, not one's first view.** Reconcile a judgement, and one's own reading of a defined concept, with the shared understanding, the refutations and primary sources, and verify a reviewer's claims before acting on them. (2026-12-29)

## 5. Requirements before a redesign

Learnt from an article by the developer of an open-source hands-on cloud learning platform on rewriting it in Rust (<https://zenn.dev/bull/articles/tenkacloud-rust-rewrite>, read 2026-12-29), checked against the sources named in each entry.

1. **Write the requirements down before the code changes.** Three parts: today's behaviour, pinned to one commit with permanent links to the lines (GitHub permalinks name a commit, so they stay readable after files move: [GitHub Docs](https://docs.github.com/en/repositories/working-with-files/using-files/getting-permanent-links-to-files)); numbered acceptance criteria, each saying where to stop the system and what to observe, not "works reliably"; and what will not be done (no success for an unsupported operation, no weakened authentication or isolation). Requirements engineering as a life-cycle process is ISO/IEC/IEEE 29148:2018 ([ISO](https://www.iso.org/standard/72089.html)).
2. **A requirement's number names its tests, and a ledger maps each number to them.** "Migrated" or "done" from an agent cannot be judged; a number that leads to a test can. The ledger says, per line, whether behaviour stayed the same or changed, and the founder approves it. Here, `docs/knowledge/project.ttl` already links parts, tests and decisions; requirements join it.
3. **Write the usability requirements too.** What is not written falls out unnoticed in a redesign (the article's simulator console lost its navigation because only its functions were listed).
4. **One core, adapters at the edges.** The rules do not read the clock, randomness, the network, Docker or a database directly; they ask a port, and each place they run supplies an adapter (ports and adapters: [Cockburn](https://alistair.cockburn.us/hexagonal-architecture)). Two copies of one flow drift (the article found one success answered 200 locally and 201 in the cloud). Here: Light and Full are adapters of one Control Plane; a launcher, storage or sign-in differs only behind a port, and the same contract tests run against each adapter.
5. **Test every crash point of an action with outside effects.** Stop after the request is accepted, after the outside system accepted it, and before its answer arrives; after a restart the action is reconciled, never repeated. Record the intent before calling the outside, and make the receiving side idempotent (the transactional outbox: [microservices.io](https://microservices.io/patterns/data/transactional-outbox.html)). An injected clock lets such tests move time without waiting.
6. **Measure before and after on the same machine, and report what got worse.** Start-up, memory, latency (median and p95), and CI time; the article's CI went from 3.3 to 19.3 minutes until release builds were split from PR checks.
7. **Build to learn, then redesign once the requirements are visible** — with the estimate of section 1 kept up to date, so the redesign is planned rather than discovered.
