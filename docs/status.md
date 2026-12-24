# Project status and delegation state

This file is the delegation switch described in `AGENTS.md` ("Delegation"). Only the version on `main` counts. The founder approves a milestone for autonomous work by merging a change that sets its **Delegation** to `approved`.

## Milestones

| Milestone | Weeks | Delegation | State |
|---|---|---|---|
| M0 Public-ready baseline and skeleton | W1–2 | approved | **gate passed** (2026-12-11): every agent deliverable of W1–W2 merged (#4–#13, #15); human items still open below (staged CI workflows, D001 reservation, settings part A) |
| M1 Local Iceberg lakehouse slice | W3–4 | approved by the founder in the agent session on 2026-12-11; recorded on `main` by #14 | **milestone gate** (2026-12-11): every W3–W4 PR is merged (#16, #17, #19–#23, #25). W3 done. W4: registry IDs done (#20, ADR-0007 accepted); integration CI staged (#21); DuckDB sandbox spike (#22) and collector/inspection design (#23) merged. Agent work left in M1: the collector and table inspection, after the ADR-0008 decision; the DuckDB product query path, now unblocked by the D003 direction (2026-12-11). Outside the roadmap: domain configuration (#25, ADR-0009 accepted), the publication boundary in `SECURITY.md` (#27), backup and restore (#28, ADR-0010: direction approved, built in M2) and sign-in through an external identity provider (#29, ADR-0011 accepted) |
| M2 ELT and medallion with Dagster | W5–7 | approved by the founder in the agent session on 2026-12-11; recorded on `main` by #31 | **milestone gate (2026-12-13), then resumed; milestone gate again (2026-12-14), after CDC stage 1 (2026-12-20) and after realistic demo sales (2026-12-21):** every W5–W7 deliverable has a PR; ADR-0015's decisions are taken (#60, 2026-12-14 and 2026-12-15); the rest of basic execution lineage/provenance was held until the CDC decisions were taken (all taken on 2026-12-15) and resumed on 2026-12-16 in roadmap order. On 2026-12-13 the founder took the decisions of the first gate (below). W5 done: generator (#34), Bronze ingestion (#35), incremental load (#37), crash tests (#38); D005 decided. W6: dbt version check (#39, ADR-0013 decisions taken), Silver (#40), Gold (#41), docs (#42), SCD2 fixture (#43), metric golden query (#44) and vendored packages (#45) merged; the preview stage 1 workflow is blocked (below). W7: lineage spike (#47), Dagster assets (#48), backup tool comparison (#50, tool B chosen), run/failure/retry (#51) and the ADR-0014 metadata extractors design (#52, approved) merged; preview stage 2 with Codespaces (#49, direction decided) merged on 2026-12-21; the two fixes found while checking it merged on 2026-12-15 (#54, #55). The ADR-0014 extractors, dbt (#57) and dlt (#58), merged on 2026-12-14, and dbt's run directories on a volume (#59) on 2026-12-16. Basic execution lineage/provenance: a spike and ADR-0015 (#60, both decisions taken), the Bronze snapshots in the dlt run reports (#63, ADR-0015 decision 3) and dbt's timing phases in the extractor's records (#64, the `execute` window of decision 4), all merged on 2026-12-16. The linker itself (decision 7) needs the collector's snapshot history (decision 6), which waits on ADR-0008. CDC stage 1 (ADR-0016, #62, merged on 2026-12-16) started on 2026-12-16 while the linker waits: item 1, the generator's change events (#65), and item 2's first part, the change-event columns in Bronze (#66), merged on 2026-12-16; item 2's second part, the Bronze commit records for the record time (decision 7, option A, decided on 2026-12-16), merged on 2026-12-20 (#67), with test cases and known issues for commit records after table maintenance merged on 2026-12-21 (#70, founder decision of 2026-12-20, below); item 3, Silver applying the change logs (decision 8, option A, decided on 2026-12-20), and item 4, Gold (`dim_customer_scd2` closes at deletes, `dim_product` carries the soft delete), aligned with Databricks AUTO CDC (one sequence per key, SCD Type 2 for Gold) and with a full load at a change of capture mode (ADR-0016 item 6), merged on 2026-12-21 (#68), every dbt test a Dagster asset check; item 5: `[cdc]` on in the shipped `generator.toml` and `bronze.toml`, so that the demo itself runs the change logs, merged on 2026-12-21 (#73); the as-of queries and their end-to-end checks merged on 2026-12-21 (#71), which completes CDC stage 1. With these, every M2 deliverable has a PR except the linker (waits on ADR-0008) and preview stage 1 (blocked, below): **milestone gate** on 2026-12-20. #72 (merged on 2026-12-21) fixed the Dagster integration test, which failed on `main` since the `dlt-runs` volume (#58) came without its init step in that test, and a timing race in one of its retry checks (independent). The design records ADR-0001 to ADR-0015 were compared with vendor practice in #69 (three amendments, documentation only), merged on 2026-12-21. The backup and restore commands with the CI restore test (#61, ADR-0010 tool B; ADR-0010 Accepted on 2026-12-15) merged on 2026-12-16. Outside the roadmap: a Japanese-output guard for agent sessions (#56). Added to M2 by the founder on 2026-12-21: realistic demo sales: the generator's demand model (#75–#77, merged on 2026-12-21); a product lifecycle, in which products are launched and discontinued and only discontinued products are deleted, replacing the fixture product `PF001` (#78, #79); and a Gold data test that deleted products keep their past sales (#80), merged on 2026-12-22. Added to M2 by the founder on 2026-12-15: change data capture (CDC) stage 1, the generator's change events through Silver and Gold, before M3 (every CDC decision is taken; ADR-0016 and the roadmap change in #62, merged); CDC stage 2, the database change-log reader, is planned after v0.1.0 (v0.2.x) |
| M3 Ontology and metric semantics | W8–9 | approved for the frame (founder, agent session 2026-12-22; roadmap "Re-plan 2026-12-22") | frame **done** (#103–#108, #111, #112): ontology screen on the pinned Open Ontologies v2.2.0 with its mappings checked against the dbt YAML; metrics screen on the recorded golden result. Next (re-plan 2026-12-24): the ontology screen built up (graph, inference, findings, data link); MetricFlow (D004) later |
| M4 API, UI and read-only MCP | W10–11 | approved for the frame (founder, agent session 2026-12-22; roadmap "Re-plan 2026-12-22") | frame **done** (#82–#86, #91, #92, #103–#110): Control Plane API, web application, Overview, catalog, lineage, agent audit with labelled sample data. Next (re-plan 2026-12-24): A1 live data, A2 local sign-in, A3 dbt editing, A4 runs, A5 dlt editing and the query editor; read-only MCP after that |
| M5 Reference demo and docs | W12–13 | approved for the frame (founder, agent session 2026-12-22; roadmap "Re-plan 2026-12-22") | frame **done** (#102, #110): one-command start, operating guide, screenshots, clean-clone run |
| M6 Release supply chain and release | W14–16 | approved for the frame (founder, agent session 2026-12-22; roadmap "Re-plan 2026-12-22") | not in the frame: the release rehearsal moved to the iterations (founder, 2026-12-22, with the skeleton scope) |

## Waiting on the founder

- [ ] Review and merge this status update. Done 2026-12-11: #4–#35; 2026-12-11 to 2026-12-13: #36–#48; 2026-12-13: #50–#52, #56; 2026-12-14: #57, #58; 2026-12-15: #54, #55; 2026-12-16: #59–#66; 2026-12-20: #67; 2026-12-21: #49, #53, #68–#77; 2026-12-22: #78–#80; 2026-12-23: #81–#87, #91–#102; 2026-12-24: #103–#112.
- [x] Review the open PRs of the frame: all merged by 2026-12-24 (#81–#112); #88, #89 and #90 closed. Still open from that item: a VM for previews, or the tunnel's domain (about 11 USD a year), needs a spending approval.
- [ ] Decisions from merged M2 PRs, not recorded as decided (tick or reject each):
  - #48: the webserver's exposure (recommended: `--read-only` now, authentication through the control plane's gateway at W10) and orjson 3.13.0 in the Dagster code location (four advisories without a fix; exposure in `demo/dagster/README.md`).
  - #47: the column-level lineage approach; #44: the revenue definition (business decision).
  - #42: how the dbt docs page gets DuckDB-WASM in the preview: from jsDelivr, or served from the preview itself.
  - Whether to report the dbt-oss findings upstream (public communication): F6 of #39 (`DO_NOT_TRACK=1` ignored), findings 1 and 2 of #40, the three unit-test findings of #43.
- [x] Change data capture (CDC), founder request of 2026-12-14: every design decision is taken (below). ADR-0016 and the roadmap change (#62), the generator's change events (#65, item 1) and the change-event columns in Bronze (#66, item 2's first part) were merged on 2026-12-16; ADR-0016 stays Proposed until its validation plan passes. Item 2's second part, the commit records for the record time (option A, decided on 2026-12-16), merged on 2026-12-20 (#67); its test cases and known issues for table maintenance merged on 2026-12-21 (#70). Of the two plan changes #65 proposed, the first was confirmed on 2026-12-20 (below: `[cdc]` stays off in `generator.toml` until item 5). The second, the product delete fixture, was replaced on 2026-12-21 by the product lifecycle (below). Silver (item 3, decision 8) and Gold (item 4), redesigned from the product's requirements and aligned with vendor practice (founder decisions of 2026-12-20, below), merged on 2026-12-21 (#68). Item 5: `[cdc]` on in the shipped generator and Bronze configuration, as #65's first plan change foresaw, merged on 2026-12-21 (#73; it used the product delete fixture `PF001` until #79); the as-of queries and their checks merged on 2026-12-21 (#71). Every stage 1 item of ADR-0016's validation plan has merged. On 2026-12-21 the founder asked for realistic demo sales instead of the fixture: the generator's demand model (#75–#77) makes random product deletes fall inside the period, a product lifecycle (discontinued, then deleted) replaced `PF001` (#78, #79), and a Gold data test checks that deleted products keep their past sales (#80), merged on 2026-12-21 and 2026-12-22. **ADR-0016 Accepted on 2026-12-22** (founder, in the agent session): every stage 1 item of the validation plan passed on `main` at 73a0248; stage 2 stays a spike before adoption (v0.2.x).
- [ ] Move the staged workflows into `.github/workflows/`: `rust.yml` (since #57 with a `cargo-deny` step and a 30-minute limit), `license-watch.yml` and the updated `ci.yml` (replaces the current one; it now also runs the domain configuration check of ADR-0009) and `integration.yml` (#21), and `demo.yml` (#34, #35: unit tests of the demo generator and of the ingestion checks) can all be moved now. `backup-restore.yml` (#61) and `codespaces-watchdog.yml` (#49) were merged while staged and can be moved now too. After the `integration.yml` move, the agent updates `pinned_in` of the Docker Compose inventory entry. From M2 on (founder decision 2026-12-11), the agent stages a new workflow in the PR that needs it, and the founder moves it into `.github/workflows/` inside that PR.
- [ ] Accept, change or reject ADR-0008 (on `main`, Proposed; merging #23 did not decide it): Polaris collector and table inspection. It adds the first third-party Rust crates (`ureq`, `serde`, `serde_json`) with `cargo-deny`, and an `mg_collector` principal. The W4 collector and inspection implementation waits on this. Part of it is decided (2026-12-13, below): `serde`, `serde_json` and the `cargo-deny` gate come in with the ADR-0014 extractors. Still open for ADR-0008: `ureq`, the `mg_collector` principal and the rest of the design. ADR-0015 decision 1 (#60, approved 2026-12-14) adds that the collector records every snapshot in a table's history, not only the current one.
- [x] The read-only storage identity for the DuckDB query path (TM-E6) moves forward: decided 2026-12-24 in the agent session (roadmap "Re-plan 2026-12-24", decision 3), built with the query editor (A5). #22 had shown that a session holding the RustFS root key can write objects under the catalog's prefix.
- [x] Re-plan 2026-12-24 (agent session): the screens operate the pipeline first (A1–A5), the look after; the ontology screen built up in parallel; decisions 1 (runs through an internal, unpublished Dagster webserver) and 2 (reasoning and validation tools of Open Ontologies, Control Plane only) as recommended. Recorded in `ROADMAP_16_WEEKS.md`.
- [ ] Review the draft ontology `demo/ontology/retail.ttl` (classes, properties, Gold mappings), including how `Order` maps: `placedAt` stays unchecked because `Order` has no table of its own; and the five proposed metric definitions shown on the metrics screen.
- [ ] Decide how DuckDB and development tools on the host reach the Polaris catalog: a loopback port on a network with outbound access (as RustFS), or clients only inside the internal network. Decided for the pipelines on 2026-12-11: dlt, dbt and Dagster run on the internal network, and only the Dagster UI is published on loopback. ADR-0008 proposes the collector inside the network.
- [ ] D002 for the pinned images: RustFS 1.0.7, PostgreSQL 18.7-alpine and Polaris 1.9.1 (server and admin tool) are pinned on `main` and recorded as `pinned` in `docs/dependencies/inventory.toml`; the decision log entry in `AGENTS.md` can record that.
- [ ] Open decisions in `AGENTS.md`: D001 (name/namespace; brief in ADR-0005), D011 (repository owner, before signing). D007 (auth): the founder decided on 2026-12-11 that Team mode with sign-in through an external identity provider is a must for v1.0.0 and not required for v0.1.0. ADR-0011 (#29, accepted) records the design. The decision log entry is the founder's to write; suggested text: "D007: Auth approach — DECIDED 2026-12-11: Local mode (per-install secret, loopback only) for v0.1.0; Team mode (OIDC sign-in through an external identity provider, TLS, role-based authorization, per-person audit) is a must for v1.0.0 (ADR-0011)."
- [ ] Proposed `AGENTS.md` amendment from the threat model (TM-A8): a comment counts as the owner's only if it is by `Roan-NB1103` and not made through a GitHub App.
- [ ] Dependabot alert 1 (moderate) on `main`, raised after #29 was merged. The agent cannot read the alert itself (HTTP 403). On 2026-12-11, cargo-audit 0.23.0 found one advisory in the repository's lockfiles: `rsa` 0.9.10 in `spikes/w10-oidc-mock/Cargo.lock` (RUSTSEC-2023-0071, a timing leak of an RSA private key; ADR-0011 "Upstream verification"). The root `Cargo.lock` has none. `rsa` comes in through `openidconnect` 4.1.0, its latest release, which requires `rsa` ^0.9.2; the fixed `rsa` 0.10.0 was released on 2026-11-08. The spike only signs test tokens with keys it generates, and a relying party only verifies. Recommendation: keep the alert open as the reminder for W10, where ADR-0011 requires a documented exception or a release on `rsa` 0.10.
- [ ] Part A account items in `docs/security/repository-baseline.md` not yet confirmed item by item.
- [ ] Preview stage 1: the workflow is blocked because `actions/upload-artifact` and `actions/download-artifact` must be pinned by commit, and the agent's GitHub access cannot read those repositories (#42). The founder can provide the two commit SHAs for the chosen releases. The Cloudflare and GitHub setup steps in `docs/adr/0004-preview-environment.md` follow.
- [ ] Delete the stale branch `claude/m1-status-after-merges`; the merged agent branches are already gone (checked 2026-12-22); agents cannot delete branches.
- [x] ADR-0013, dbt v2 with DuckDB's own driver (2026-12-13, in the agent session): decision 1 accepted (dbt-oss 2.0.15 with DuckDB's own library as driver, points 1–6); decision 2, option (a): `mg_writer` keeps no drop privilege, models stay incremental, and a rebuild is a manual step by the catalog administrator. The record becomes Accepted when its validation item 2 passes on arm64 hardware.
- [x] How decisions are recorded (founder, 2026-12-14, in the agent session): the founder takes decisions and changes to the plan in the agent session; the agent records them in the open PRs (status lines of ADRs, progress records, this file). Merging a PR does not by itself decide the proposals inside it.
- [x] ADR-0015 decision 1, run provenance (2026-12-14, in the agent session; #60 still open): as proposed. Bronze links are exact, recorded by `ingest.py` around each dlt load; Silver and Gold links are inferred from dbt's `execute` timings and carry their confidence; otherwise `ambiguous`, `unattributed` or `missing` instead of a guess; the collector records every snapshot in a table's history (a change to ADR-0008). Decision 2 stays open. The founder asked to hold further work until a separate design request.
- [x] ADR-0015 decision 2, run provenance (2026-12-15, in the agent session; #60 still open): as recommended. The OpenLineage export comes later (the roadmap's "OpenLineage depth", or an OpenLineage consumer in scope); the mapping of the records to OpenLineage jobs, runs and datasets is fixed now, so nothing has to be collected again. ADR-0015 stays Proposed until its validation plan passes.
- [x] #61's restore rule (2026-12-15, in the agent session; #61 still open): accepted. A restore leaves out of the object store what the restored catalog does not reference (files of tables it does not name; metadata files of the same or a later version than a table's current one); the archive keeps them. Otherwise dlt brings back a table created during the backup and loads its rows twice. The founder's idea of declaring every table in the catalog in advance is kept as a later improvement; the rule stays as the safety net. ADR-0010 and #61's progress record note it.
- [x] #61's security rule 1 (2026-12-15, in the agent session; #61 still open): accepted. The secrets file of an archive may hold only ASCII `MG_NAME=VALUE` lines with letters and digits as values, and comments; backup and restore both refuse anything else, so a crafted archive cannot set Compose variables, a port binding or shell syntax. Secrets with other characters cannot be set by hand.
- [x] #61's security rule 2 (2026-12-15, in the agent session; #61 still open): accepted. The catalog dump is restored with `pg_restore` as `polaris`, the owner of the Polaris database and schema and not a superuser, with `--no-owner --no-privileges --exit-on-error` and without the schema entry; SQL in a crafted dump runs only with the owner's rights.
- [x] ADR-0010 Accepted (2026-12-15, in the agent session; #61 still open): its validation plan passed with #61 (local runs of `deployments/compose/tests/backup-restore.sh`); resource IDs are re-tested in W15, once the registry exists. The CI restore test runs once `backup-restore.yml` is moved into `.github/workflows/`. With this, every decision inside the open M2 PRs is taken.
- [x] CDC basic direction (2026-12-14, in the agent session): as recommended. Bronze stays an append-only change log that keeps every event, so Silver and Gold can be rebuilt from it. Applying changes (the current state, deletes, SCD2 history) happens in dbt's Silver and Gold, not in the write to Iceberg: dlt 1.33.0's Iceberg merge calls PyIceberg's `upsert` and does not apply deletes. File and database sources are brought to one change-event shape before Silver: operation type, a sequence column, source time, transaction ID and provenance. ADR-0016 will record it with the open CDC decisions (above).
- [x] CDC demo data (2026-12-14, in the agent session): option A, as recommended. The existing generator is extended: every row gets an operation type (insert, update or delete) and a sequence number assigned when the change happens at the source, so a late-arriving row keeps its earlier number; delete events are added. Not chosen: option B, a separate change-log dataset with before and after images next to the current files. Design intent, to be verified when built: deletes are drawn from a random stream of their own and placed after the entity's last activity, so the values of existing rows and the revenue golden results (#44) stay as they are; only the generator's golden checksums are recorded again.
- [x] CDC delete semantics (2026-12-14, in the agent session): soft deletes, as recommended. Silver's current-state tables keep a deleted row, with `is_deleted` and `deleted_at` (the source time of the delete); the versions table keeps the delete as a row of its own; Gold's SCD2 dimension closes the last window at the delete time and opens a new version if the key comes back, and Gold still never removes rows. Rows are not physically removed (deletes by DuckDB on Iceberg tables are not verified). The demo emits deletes only for customers and products, so the revenue golden results stay as they are. Erasure of personal data is a separate, later decision. The founder asked how a restored row and the state at a past point are reproduced; the agent's answer goes into ADR-0016 as proposed design: past states are read from the versions table, not from the current-state flag; a point in time is an instant in UTC or a sequence number, windows are half-open and ties are broken by the sequence number; restoring tables to an earlier snapshot is for recovery, not for reading past states.
- [x] CDC record time (2026-12-14, in the agent session): as recommended, from the first stage. The versions table carries, next to the source time, the time at which each change was committed to Bronze, so the state known to the platform at a past moment (a past report) can be reproduced as well as the state at the source at a past moment. Gold's SCD2 dimension keeps one time axis, the source time. The record time comes from the Bronze commit of each load, which ADR-0015 decision 1 records; dlt's load ID (the time at which the load package was created) is close to it but earlier. A late-arriving delete in the demo data tests it.
- [x] CDC database change-log reader (2026-12-15, in the agent session): option A, as recommended. It is added after the generator's change events work through Silver and Gold: a source PostgreSQL in an optional Compose profile (started only on request; the default Playground does not run it, and it follows the Compose rules: loopback ports, no default credentials, secrets from files), read with dlt's `pg_replication` source (PostgreSQL logical replication). A spike comes first and decides adoption: pinned version and license, how deletes arrive, and whether the commit time and the LSN (the position in PostgreSQL's write-ahead log) are available for each change. Not chosen: Debezium (a Java runtime, heavier images, more credentials and ports) and no database reader at all (the generator alone).
- [x] CDC place in the roadmap (2026-12-15, in the agent session): option A, as recommended. Stage 1 (the generator's change events, Silver's current state with soft deletes and the versions table, Gold's SCD2 closing at deletes, fixtures and as-of tests) is an added M2 deliverable, done before M3: about one week, so M3 and later shift by about a week. Stage 2 (the source PostgreSQL read with dlt's `pg_replication`, after a spike) comes after v0.1.0 and is listed as planned under "Beyond v0.1.0" (v0.2.x). Reasons: Gold's shape is settled before M3 maps the ontology to it and reconciles metric results; the roadmap's "at most one integration spike at a time" and its reserve of about 25% stay intact. Not chosen: both stages in M2 (about two weeks' shift, overlapping spikes); stage 1 in M5 (Gold changes after M3, so M3's work is redone); both after v0.1.0.
- [x] CDC breaking change of keys and columns (2026-12-15, in the agent session; #62 still open): approved, as recommended (escalation trigger "breaking schema change"). The version key of `customer_versions` and `dim_customer_scd2` is built from the sequence number instead of `updated_at`, so two changes in the same second do not collide; Silver's `customers` and `products` and Gold's `dim_product` gain `is_deleted` and `deleted_at`. No release uses these tables yet. Not chosen: keeping the key and forbidding same-second changes in the generator (stage 2's PostgreSQL cannot guarantee it).
- [x] CDC record time, where Silver reads it (2026-12-16, in the agent session): option A, as recommended. `ingest.py` appends one commit record per load and Bronze table (load ID, table, snapshot ID, commit time) to a Bronze table of its own, and a later run fills a record that a crash left out; Silver joins the records on `_dlt_load_id` and the table name, so Silver and Gold stay rebuildable from the catalog alone and the backups hold the records with the tables. Not chosen: option B, dbt reads the run reports from their volume. ADR-0016 decision 7, recorded and implemented in #67.
- [x] #67's rule for the commit records (2026-12-20, in the agent session; #67 merged the same day): confirmed. Every record is derived from the table's own metadata by one rule (`iceberg-added-files/v1`), also when it fills a record that a crash left out; it is never copied from the run report, so no record depends on the `dlt-runs` volume. Not chosen: copying from the run report where one exists.
- [x] Commit records that cannot be derived (2026-12-20, in the agent session, when the founder accepted #67): test cases and a known issue are enough for now; no repair is built. #70 adds the cases on real Iceberg tables (snapshot expiry and rewrites between a load's commit and its record) and documents them, with an operating rule: maintenance on a Bronze table only when `status` shows no load without a record. One case is not a stop but a wrong record (a rewrite of exactly one unrecorded load gets the rewrite's time); it is listed as a known issue, with a small check planned.
- [x] Vendor practice first (2026-12-20, in the agent session): every design and module is first aligned with established practice of vendor products; the project's own ideas and problems come after. Where vendors differ, the agent chooses and reports afterwards instead of waiting for a decision. Done the same day: Silver and Gold follow Databricks AUTO CDC (one sequence per key, SCD Type 1 and 2, soft deletes as Fivetran's), the capture-segment rule and the Gold as-of rule withdrawn, a change of capture mode starts with a full load and a key missing from it is deleted (Airbyte's refresh, Debezium's initial snapshot, AUTO CDC FROM SNAPSHOT), all in #68; ADR-0001 to ADR-0015 compared in #69.
- [x] Frame first (2026-12-22, in the agent session): the founder approved building the whole application frame in five days, every screen of M3–M6 on real data and Open Ontologies included, before their design proposals and before the internal design is deepened with them; recorded in `ROADMAP_16_WEEKS.md`, "Re-plan 2026-12-22". The scheduled runs stay paused and the PR rules stay as they are. The M2 items still open (the linker, after ADR-0008; preview stage 1) move to the iterations. Later the same day the founder narrowed the frame to a skeleton (layout, operation feel, charts and indicators; their logo, screen drafts and palette come later) and, after a spike, chose Laravel Rust as its base (ADR-0017, #92) with three items approved together: Rust 1.99.0 (#91); dependency checks of the web application limited to licenses, sources and advisories, the per-crate allowlist kept for the core; BSD-3-Clause, ISC, Zlib and CDLA-Permissive-2.0 allowed for the web application. The React-only shell and Overview (#88, #89) are superseded and the Control Plane in Compose (#90 and its follow-up) is paused; the roadmap section and the five days were updated accordingly.
- [x] Realistic demo sales (2026-12-21, in the agent session): the founder asked for demo data closer to retail instead of checks fitted to uniform sales: a few long-sellers, more orders in holiday periods such as the year end and Golden Week, a random seasonal weighting per product and short random trends, with constant hyperparameters. The agent's plan, approved the same day, adds a long tail of rarely sold products and moves the demo period over the year end (#75–#77), then a product lifecycle in which a product is discontinued and later deleted, replacing the fixture product `PF001`, and a Gold check that deleted products keep their past revenue. Done: #75–#77 (merged on 2026-12-21) and #78–#80 (merged on 2026-12-22).
- [x] CDC Silver redesign (2026-12-20, in the agent session): Silver is redesigned from the requirements of the finished product before Gold (item 4) starts. The founder found that #68 was verified only on the generator's data and kept known gaps as "demo only": two changes of one key with the same `updated_at` in a source without change events become one version and the other is lost without a failing test (the checker shares the rule); deletes are invisible to such sources; the rollback note removed Bronze, the system of record, with `reset.sh`. The redesign keeps the product's contracts and invariants (Bronze append-only and the base of every rebuild, a declared capture mode per source table, no silent loss, one shape for deletes, deterministic rebuild of Silver and Gold from Bronze) and simplifies only what v0.1.0 implements and measures; each simplification is recorded with its connection point. #68 stays a draft and is reworked; M3 shifts further (estimate in the design record).
- [x] CDC Silver input shapes (2026-12-20, in the agent session): option A, as recommended. Silver handles both shapes of a Bronze table: a table with the change-event columns gets the CDC rules (order by `_mg_seq`, tombstones, `is_deleted`), a table without them keeps today's rules (the latest row by `updated_at`); Silver's columns are the same either way. With this, the first of #65's plan changes is confirmed: the `[cdc]` table stays off in `generator.toml` until item 5. Not chosen: option B, a CDC-only Silver with `[cdc]` turned on now and items 3 and 4 in one PR. ADR-0016 decision 8, recorded and implemented in #68.
- [x] Scheduled runs paused (2026-12-16, in the agent session): the founder stopped the four daily scheduled runs (D013) until they allow a restart. The scheduled tasks are disabled, with their schedules and prompts kept; until the restart, the agent does no work for a scheduled-run notification. Work the founder asks for in the session goes on.
- [x] #58's two implementation notes on ADR-0014 (2026-12-15, in the agent session; #58 merged on 2026-12-14): accepted. dlt's schema is written as JSON by `ingest.py` and read as JSON by the extractor, because dlt 1.33.0's schema export writes YAML only; a pipeline's `writes` come from the data tables of its schema, and the rows of one load from that load's run. ADR-0014's status line and its notes record it.
- [x] #59's differences from ADR-0014 decision 6 (2026-12-15, in the agent session; #59 still open): accepted. `scripts/dagster.sh export-runs` copies the two files the extractor reads to the host instead of a read-only mount of the `dbt-runs` volume, and retention keeps the newest 50 run directories without recording what was exported. #59 adds both points to ADR-0014's implementation notes.
- [x] Backup tool for ADR-0010 (2026-12-13, the founder's comment on #50, then #50 merged): B, `pg_dump` + `rclone copy` + `age`, as the comparison in `spikes/w7-backup-tools/` proposed.
- [x] Run settings of #51 (2026-12-13, the founder's comment on #51, then #51 merged): one run at a time, up to two retries, a 30-minute runtime limit.
- [x] ADR-0014, dbt and dlt metadata extractors (2026-12-13, the founder's comment on #52, then #52 merged): both decisions as proposed (own extractors on the public artifacts with the three key formats; dbt's run files on a volume, newest 50 runs).
- [x] First third-party Rust crates (2026-12-13, in the agent session): `serde` and `serde_json` for the ADR-0014 extractors, with `cargo-deny` checking licences and advisories of every Rust dependency. `ureq` and the rest of ADR-0008 stay open.
- [x] Preview stage 2 direction (2026-12-13, in the agent session): GitHub Codespaces within the free quota instead of a VM for now; #49 implements it and amends ADR-0004.
- [x] Japanese-output guard for agent sessions (2026-12-13, in the agent session): #56 merged; the cloud environment's setup script runs its installer; item 6 of the four scheduled-run prompts now asks for Japanese in every text the founder sees (the other items unchanged).
- [x] Update the prompt of the four scheduled tasks to `docs/progress/` (done by the agent at the founder's request, 2026-12-11; times and session unchanged).
- [x] Accept ADR-0007, registry IDs and canonical keys (2026-12-11, by merging #20 as the ADR proposed).
- [x] Approve ADR-0012, pipeline definitions editable from the GUI (2026-12-11, after merging #32, in the agent session): the design and both open questions as proposed. GUI editing comes after v0.1.0 together with Team mode, and Team mode protects production by default. The record becomes Accepted when its validation plan passes.
- [x] D005: CC0-1.0 confirmed as the license of the synthetic demo data (2026-12-11, in the agent session; recorded by this update). Suggested text for the `AGENTS.md` decision log, which only the founder edits: "D005: Demo data — DECIDED 2026-12-10: self-generated synthetic data with a seeded generator; data license CC0-1.0, confirmed 2026-12-11 (`demo/generator/DATA-LICENSE.md`)."
- [x] Approve leaving orjson out of the Bronze ingestion, with dlt on simplejson, because orjson 3.13.0 has four advisories without a fix (security change; 2026-12-11, by merging #35).
- [x] Approve M2 (2026-12-11, in the agent session; recorded by #31). With it the founder decided:
  - D003: the direction of ADR-0006 (PyIceberg as reference writer; DuckDB as query engine and, through dbt, as writer of Silver/Gold). ADR-0006 becomes Accepted when its open validation items pass in M2. Suggested text for the `AGENTS.md` decision log, which only the founder edits: "D003: Local Iceberg writer and DuckDB catalog interaction — direction DECIDED 2026-12-11: PyIceberg reference writer; DuckDB query engine and transformation writer through dbt (ADR-0006, Accepted after its M2 validation)."
  - Pipelines run on the internal network; only the Dagster UI is published on loopback.
  - dbt v2: dbt OSS v2 (Apache-2.0) is tried first in W6, with dbt Core 1.x and dbt-duckdb as fallback. The proprietary dbt distribution is neither bundled nor required.
  - Column-level lineage: built with an open source SQL parser and the project's own logic, not taken from the proprietary dbt distribution. A comparative spike in W7 chooses the approach. Candidates: Apache DataFusion (Rust) first; sqlglot (Python); DuckDB's own parser; and a small lineage-only intermediate representation of the project's own, fed by a DuckDB-dialect parser, where an unknown function gets the conservative rule "the output depends on every argument". The lineage data model is fixed first and does not depend on the analyzer: which analyzer and version produced an edge, and whether the edge is exact, conservative or unresolved. Strict SQL checks are left to DuckDB itself (for example `EXPLAIN` against empty tables with the right columns).
  - Pipeline definitions are to be editable from the GUI later (as in a hosted dbt product). ADR-0012 proposes the structure first, including an approval flow with a sudo-like, time-limited elevation for administrators.
- [x] Approve the direction and timing of ADR-0010, backup and restore (2026-12-11, by merging #28: the five rules, and M2 instead of W15). It becomes Accepted when its validation plan passes.
- [x] Accept ADR-0011, sign-in through an external identity provider (2026-12-11, by merging #29, including the parts the agent had proposed: TLS, role-based authorization, per-person audit, and the validation plan as the v1.0.0 release check).
- [x] Accept ADR-0009, domain configuration (2026-12-11, in the agent session, on its three points: identifiers shared by all environments, preview as the third environment, bind addresses out of scope; recorded by #24).
- [x] Approve M1 (2026-12-11, recorded by #14).
- [x] Allow `extensions.duckdb.org` in the Claude Code cloud environment (approved 2026-12-11); the extensions are fetched and checksummed in the W3 and W4 spikes.
- [x] Switch to public and GitHub settings part B (2026-12-10).
- [x] Move `.github/workflows-pending/ci.yml` to `.github/workflows/ci.yml` (2026-12-10, df61402); green on `main` and on the agent PRs.
- [x] SessionStart hook fix for a stale Docker pid file (2026-12-10, 79736a3).

## Progress log

One file per agent PR in [`docs/progress/`](progress/), named `<YYYY-MM-DD>-<short-slug>.md`, so that parallel feature branches never conflict on this file. Feature PRs do not edit this file; the agent updates the "State" column and the list above in a separate small PR at each milestone gate.

## Current architecture

State of `main` at 12aae6e (2026-12-11). Solid boxes and lines exist on `main` and are tested; dashed ones are designed or planned and not built yet. The target architecture is in ADR-0001.

The pictures are PNG files rendered from the Mermaid sources below them, so that they show everywhere, including the GitHub mobile app (which does not render Mermaid). After changing a source, save the block to a file and render it again: `npx -y @mermaid-js/mermaid-cli@11.17.1 -i <file> -o docs/architecture/<overview|core-concepts>.png -s 2 -b white`.

### Overall picture

![Overall picture of the current architecture](architecture/overview.png)

<details>
<summary>Mermaid source of this picture</summary>

```mermaid
flowchart TB
  subgraph HOST["Developer host"]
    CLI["morrow-glow CLI: doctor"]
    TOOLS["Host S3 clients (development tools)"]
  end

  subgraph PLAY["Compose Playground (deployments/compose)"]
    RFS[("RustFS 1.0.7: S3 storage; internal network + loopback 127.0.0.1:9000")]
    subgraph INT["internal network: no outbound access, no published ports"]
      LBOOT["lakehouse-bootstrap (job): bucket, catalog, roles, demo.events"]
      POL["Apache Polaris 1.9.1: Iceberg REST catalog, credential vending off"]
      PBOOT["polaris-bootstrap (job)"]
      DBSETUP["polaris-db-setup (job)"]
      PG[("PostgreSQL 18.7: Polaris persistence")]
    end
  end

  subgraph SPIKES["Spikes on the internal network (measurements, not product code)"]
    W3["W3 Iceberg writers: PyIceberg, DuckDB"]
    W4["W4 DuckDB query sandbox"]
  end

  subgraph NEXT["Designed or planned (not built)"]
    COL["Polaris collector + table inspection (ADR-0008, proposed)"]
    CP["Control plane: REST/OpenAPI, MCP gateway (W10)"]
    UI["Web UI (W11)"]
    ELT["dlt, dbt, Dagster (W5-W7)"]
    SEM["Open Ontologies, MetricFlow (W8-W9)"]
  end

  CLI -->|"inspects containers via docker"| PLAY
  TOOLS -->|"S3 on loopback"| RFS
  LBOOT -->|"management + REST API"| POL
  LBOOT -->|"S3"| RFS
  POL -->|"Iceberg metadata"| RFS
  POL --> PG
  PBOOT --> PG
  DBSETUP --> PG
  W3 --> POL
  W4 --> POL
  W3 --> RFS
  W4 --> RFS
  UI -.-> CP
  CP -.-> COL
  COL -.-> POL
  CP -.-> SEM
  ELT -.-> RFS

  classDef planned stroke-dasharray: 5 5
  class COL,CP,UI,ELT,SEM planned
```

</details>

Repository checks (not in the diagram): pre-commit runs gitleaks, actionlint, zizmor, the dependency inventory check and the domain check (ADR-0009) on every commit. CI runs the hygiene workflow (`ci.yml`); the Rust, license-watch and integration workflows are staged for the founder to move.

### Core concepts

![Core concepts of the current architecture](architecture/core-concepts.png)

<details>
<summary>Mermaid source of this picture</summary>

```mermaid
flowchart TB
  subgraph MODELS["Separate models, each with one source of truth (ADR-0001)"]
    PHY["Physical metadata: Polaris + Iceberg (running)"]
    EXE["Execution lineage: Dagster, dbt, dlt (W5-W7)"]
    ONT["Business ontology: Open Ontologies (W8)"]
    MET["Metric semantics: MetricFlow (W9)"]
  end

  subgraph IDENT["One identity graph (ADR-0007, accepted)"]
    KEY["CanonicalKey: identity in the source system, e.g. physical-table:v1:env/connector/catalog/namespace/table-uuid"]
    RID["ResourceId: opaque UUIDv7 minted once by the registry, e.g. tbl_..."]
    HIER["Key hierarchy: catalog > namespace > table > snapshot or column (field ID)"]
  end

  REG[("Registry in PostgreSQL: IDs, provenance, sync cursors (W10)")]
  CP["Control plane: the only policy enforcement point (W10)"]
  CLIENTS["UI, CLI, MCP agents"]
  NAMES["config/domains.toml (ADR-0009): identifiers shared by all environments, site domains per environment"]

  PHY -.->|"collector (ADR-0008, proposed)"| KEY
  EXE -.-> KEY
  ONT -.-> KEY
  MET -.-> KEY
  KEY -->|"maps to"| RID
  HIER --- KEY
  RID -.-> REG
  CLIENTS -.-> CP
  CP -.-> REG
  NAMES -->|"IRI base and API group for published identifiers"| ONT

  classDef planned stroke-dasharray: 5 5
  class EXE,ONT,MET,REG,CP,CLIENTS planned
```

</details>

Built today: the key and ID types and their tests (`crates/metadata-core`), the dbt and dlt metadata extractors (ADR-0014), the running catalog and storage, and the domain configuration. Not built: the registry, the collector and every other model; they are dashed.

### Project tree with status

Legend: **done** = on `main` and tested; **spike** = measurement, not product code; **staged** = waits for the founder to move it; **design** = ADR proposed, not built; **planned** = roadmap week, nothing yet.

```text
morrow-glow/
├── AGENTS.md, CLAUDE.md                  done     agent rules (founder-owned)
├── GRAND_DESIGN.md, ROADMAP_16_WEEKS.md  done     design and plan
├── README.md, LICENSE, NOTICE,
│   CONTRIBUTING.md, SECURITY.md          done     Phase P baseline (W1)
├── Cargo.toml, rust-toolchain.toml,
│   deny.toml                             done     workspace: apps/cli, crates/*, connectors/dbt, dlt;
│                                                  serde, serde_json, checked by cargo-deny (#57)
├── .claude/                              done     session-start hook, permission rules (founder-owned)
├── .github/
│   ├── workflows/ci.yml                  done     hygiene: gitleaks, actionlint, zizmor
│   ├── workflows-pending/                staged   ci.yml (adds the domains check), rust.yml,
│   │                                              license-watch.yml, integration.yml
│   ├── CODEOWNERS, dependabot.yml,
│   │   pull_request_template.md          done
│   └── ISSUE_TEMPLATE/                   planned
├── apps/
│   ├── cli/                              done     `doctor` (W2); `extract dbt`, `extract dlt` (ADR-0014, W7);
│   │                                              `inspect` design (ADR-0008); `init`, `up` planned
│   └── web/                              planned  React UI (W11)
├── crates/
│   ├── metadata-core/                    done     ResourceId, CanonicalKey (ADR-0007, W4); no caller yet
│   ├── connector-sdk/                    done     ArtifactSource trait and records (ADR-0014, #57);
│   │                                     design   CatalogSource trait (ADR-0008)
│   ├── control-plane/                    planned  Axum, REST/OpenAPI, MCP gateway (W10)
│   └── security-core/                    planned  authn/authz, audit (W10)
├── connectors/
│   ├── polaris/                          design   collector (ADR-0008)
│   ├── dbt/, dlt/                        done     metadata extractors (ADR-0014, #57, #58)
│   └── dagster/, duckdb/                 planned
├── services/*-adapter/                   planned  ontology, semantic, lineage adapters (W8-W9)
├── config/
│   ├── domains.toml                      done     single source of domains (ADR-0009)
│   └── generated/                        done     written by tools/domains.py
├── deployments/
│   ├── compose/                          done     RustFS, PostgreSQL, Polaris, bootstrap jobs,
│   │                                              compose.sh, health.sh, reset.sh, smoke-test.sh
│   └── helm/, opentofu/, cloudflare/     planned  specification and dry runs only
├── demo/                                 planned  data, ingestion, dbt, dagster, ontology,
│                                                  metrics, mcp, dashboard (W5-W13)
├── spikes/
│   ├── w2-iceberg-polaris-rustfs/        spike    compatibility (#12)
│   ├── w3-iceberg-writer/                spike    writers (#17; ADR-0006 proposed, D003)
│   └── w4-duckdb-sandbox/                spike    query sandbox (#22; known gaps in TM-D1)
├── tools/
│   ├── domains.py                        done     ADR-0009
│   ├── license_watch.py                  done     dependency inventory checks
│   └── observe-egress*.sh                done     outbound traffic observation of an image
└── docs/
    ├── status.md                         done     this file
    ├── adr/                              done     0001-0009: 0005, 0006, 0008 proposed; the rest accepted
    ├── progress/                         done     one record per PR
    ├── security/                         done     threat model, telemetry inventory, repository baseline
    ├── dependencies/                     done     inventory.toml
    ├── review/                           done     design review (2026-12-10)
    ├── architecture/                     done     pictures of this file (rendered Mermaid)
    └── runbooks/, tutorials/, blog/      planned
```
