# Founder decisions

The record behind `AGENTS.md`: product decisions (D-numbers) and the working agreements for agents, with when and why. `AGENTS.md` holds only the rules as they apply now; when a rule changes, the change and its date are added here. Business and commercial decisions are tracked privately, not in this repository.

## Product decisions

- D001: Project name, owned domain / IRI namespace (w3id.org or domain), package and image names, trademark check — OPEN; working name `morrow-glow`; reserve before first tag (W2).
- D002: Exact upstream versions and images — OPEN; pin after integration spikes.
- D003: Local Iceberg writer and DuckDB catalog interaction — OPEN; test W3.
- D004: MetricFlow supported dialect for demo — DECIDED 2026-12-30: MetricFlow 0.214.0 runs on DuckDB and meets the golden results exactly, so it is the engine, used as a library ([ADR-0025](adr/0025-metrics.md)); the fallback, a small SQL compiler of our own, was tried and is not used. The founder's definition of revenue (cancelled orders out, returns taken from the day of the sale, counted on the day the payment was completed) is recorded there.
- D005: Demo data — DECIDED 2026-12-10: self-generated synthetic data with a seeded generator; data license candidate CC0-1.0, confirm W5.
- D006: Open Ontologies — DECIDED 2026-12-10: core component (ADR-0003). Persistence/write model — OPEN; test W8.
- D007: Auth approach for loopback demo and public deployments — OPEN; threat-model W1. Constraint: demo auth refuses non-loopback bindings.
- D008: Signing and release identity separation — OPEN; validate W14.
- D010: Local object store — DECIDED 2026-12-10: RustFS (ADR-0002); MinIO not used.
- D011: Repository owner (personal account vs GitHub organization) — OPEN; decide before first signed release because image namespace and signing identity depend on it.
- D012: Operating phase — DECIDED 2026-12-10: Phase P (public personal portfolio); Phase O on triggers in `GRAND_DESIGN.md` §8.
- D013: Agent delegation — DECIDED 2026-12-10: per-milestone approval via `docs/status.md`, one draft PR per issue, four daily scheduled runs about 5 h 5 min apart (JST 04:57, 10:02, 15:07, 20:12) that work until the plan's 5-hour usage limit; weekly limits not managed for now. Amended 2026-12-10: one feature branch per deliverable from `main`, independently mergeable (`AGENTS.md` 3.2 and 3.5).
- D014: Preview environment for hands-on review of PRs (PC and phone, Google account sign-in) — DECIDED 2026-12-10: two stages (ADR-0004). Stage 1, no cost: static artifacts per feature branch on Cloudflare Pages behind Cloudflare Access with Google sign-in. Stage 2, around W7 and only after spending approval: a VM sized from W2 measurements, reachable only through an authenticated tunnel.

## Working agreements for agents

| Date | Agreement | Now in `AGENTS.md` |
|---|---|---|
| 2026-12-10 | Autonomy per milestone, approved through `docs/status.md`; one draft PR per deliverable; one independent feature branch per deliverable from `main` (D013) | 3.2, 3.5 |
| 2026-12-10 | Trust rule: only reviewed `main` instructs; the owner's review comments instruct within their PR (design review B-9) | 1 |
| 2026-12-10 | Owner and owner-supervised agent commits exempt from DCO sign-off (design review B-10) | 3.4 |
| 2026-12-10 | Four daily scheduled runs about 5 h 5 min apart, aligned to the plan's 5-hour usage window (D013) | 3.1 |
| 2026-12-16 | Scheduled runs paused at the founder's request; only the founder resumes them, in the agent session | 3.1 |
| 2026-12-21 | Small PRs (about 100 lines, split above 400) with a short two-section description; no AI-assistance section or footer (Google Engineering Practices, "Small CLs"; SmartBear's code review study); the size part replaced on 2026-12-30 | 3.5 |
| 2026-12-21 to 2026-12-23 | Review rounds of at most about three items, opened with a roadmap; decision questions with what the decision needs; trial merges before asking; data checks with the pinned DuckDB | 3.6 |
| 2026-12-22 | Exactly one **Decision:** line per PR | 3.5 |
| 2026-12-23 | Disclosure: design and evidence public; unfixed vulnerabilities and deployment facts never in public text | 2 |
| 2026-12-24 | Operations surface: users act through the web UI, administrators through the `morrow-glow` CLI; scripts are developer tools (ADR-0018) | 3.3 |
| 2026-12-27 | No magic numbers in code, configuration and comments (refactor R0 before the next milestone, then the rule for all code) | 5 |
| 2026-12-27 | The footer the cloud environment appends to PR bodies, comments and reviews stays (it is added on every write and marks agent text posted under the owner's login, TM-A8); agents still write none themselves | 3.5 |
| 2026-12-27 | `AGENTS.md` organised by workflow; history moved here; the starter prompt dropped, because Claude Code loads `AGENTS.md` through `CLAUDE.md` in every session | — |
| 2026-12-29 | Design review at every PR (before implementing and before opening) and at the start and completion of every milestone: "simple" judged across the whole architecture at each level; an independent reviewer asked to refute, returning support and refutation with a support rate per claim; the most reliable reconciled information is right, not the agent's first view (founder, agent session, after #148 shipped a hand-written HTTP client while hyper's client was already a dependency) | 3.8 |
| 2026-12-29 | Spec-driven work: an interface is specified in `docs/architecture/interfaces.md` (and `openapi.json`) and passes the design review before code; upstream behaviour the code relies on is pinned by a test against the real image (founder, agent session; #152) | 3.3 |
| 2026-12-30 | Deny pattern for merging narrowed from `gh api *merge*` to the pull-request merge endpoint, `gh api *pulls/*/merge*` (`.claude/settings.json`, changed by the founder in #159). Reason: matching the word anywhere stopped agents from creating PRs and from writing titles and bodies that only contained it. Merging itself stays forbidden (`AGENTS.md` section 2, the cloud environment's own rules) and `*auto_merge*` stays denied | 2 (unchanged) |
| 2026-12-29 | Sessions start from the document map `docs/README.md`; whole-repository document checks (map coverage, links, interfaces) run before a PR and in CI, not on commit, so a person's commit is not stopped by another file (founder, agent session; #153) | 3.1, 3.5, 3.7 |
| 2026-12-30 | After every merge the agent builds and tests `origin/main` itself (fresh worktree, empty build cache) and names the commit tested; a report of passing checks names what was checked and the checks not run. Reason: #150's merge commit on `main` defined `http1::TIMEOUT` twice although the trial merge had passed, and a shared build cache once ran a test binary built from a deleted worktree (fixed in #157) | — |
| 2026-12-30 | As few PRs as possible, one per feature that can be tried on the screen, without a line limit: waiting for the checks of many small PRs cost more than it gave | 3.5 |
