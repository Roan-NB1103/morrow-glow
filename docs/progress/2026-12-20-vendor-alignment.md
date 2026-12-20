# Design records compared with vendor practice (ADR-0001 to ADR-0015)

- Date: 2026-12-20
- PR: [#69](https://github.com/Roan-NB1103/morrow-glow/pull/69) (draft), branch `claude/m2-vendor-alignment` from `main` (independent of the open CDC PRs)
- Milestone: M2 (approved)
- Instruction: the founder, in the agent session on 2026-12-20: first align every design and module with established practice of vendor products; the project's own ideas and problems come after; where vendors differ, the agent chooses and reports, instead of waiting for decisions.

## Acceptance test

Every design record on `main` (ADR-0001 to ADR-0015) is compared with what vendor products and open standards do, with a public source. Each record is either aligned (no change) or changed in this PR, with the reason; nothing is left as an open question. ADR-0016 (change data capture) was aligned in the same session in its own PRs (#68: Databricks AUTO CDC for Silver and Gold, a full load at a mode switch).

## Result

Sources were read on 2026-12-20, except where a verdict carries †: there the comparison rests on the products' well-known behaviour and was not re-read for this audit; none of those rows changes a record. "Aligned" means the record already does what the named products do.

| ADR | What it decides | Vendor practice compared | Verdict | Change |
|---|---|---|---|---|
| 0001 Architecture | One control plane, sources of truth per model, adapters at every upstream, loopback-first runtime, code-executing components in their own trust zone | Catalogs and platforms with one API in front of separate stores (OpenMetadata, DataHub, Unity Catalog) | Aligned † | None |
| 0002 RustFS | A local S3-compatible object store | Iceberg's S3 FileIO works against any S3-compatible store | Aligned † (a product choice behind the S3 API) | None |
| 0003 Open Ontologies | The ontology component | Founder decision (D006); no vendor comparison changes a decided product goal | Not compared | None |
| 0004 Preview environment | Static previews per branch behind Cloudflare Access with Google sign-in | Preview deployments per branch (Cloudflare Pages, Vercel, Netlify) behind an identity-aware proxy | Aligned † | None |
| 0005 Names and namespaces | Working name, reserved names until D001 | RFC 2606 and RFC 6761 reserved names | Aligned † | None |
| 0006 Iceberg writers | PyIceberg as reference writer, DuckDB as engine and dbt's writer, iceberg-rust not a writer | The Iceberg project's own clients; DuckDB's `iceberg` extension writes through a REST catalog (DuckDB 2.0 documentation) | Aligned | None |
| 0007 Resource IDs | A minted UUIDv7 and a canonical key from native IDs (Iceberg `table-uuid`, field ID, snapshot ID) | Unity Catalog `table_id` (UUID) beside the full table name (Unity Catalog API documentation, tables); OpenMetadata entity `id` (UUID) beside `fullyQualifiedName` (OpenMetadata API reference, tables); Iceberg `table-uuid`; OpenLineage dataset naming | Aligned on the two-identifier model; missing the open-standard name for export | Amendment "Interchange names": the OpenLineage name (storage location as dataset, `TABLE` symlink `{catalog}.{namespace}.{table}` in the catalog URI's namespace) stored next to the locator; DataHub URNs not adopted, since DataHub derives them from OpenLineage events |
| 0008 Polaris collector | Read-only collector over the Iceberg REST API with its own principal and metadata-only grants | Catalog tools' Iceberg connectors (OpenMetadata, DataHub) read the REST catalog's metadata with a read-only principal | Aligned † | None |
| 0009 Domain configuration | One file for domains and identifiers, generated dependents, checks for hard-coded copies | One values file rendered into dependents (Helm values, Kustomize) | Aligned in shape †; the checker is the project's own and small | None |
| 0010 Backup and restore | Definitions in git; catalog dump before objects; off-device copy; separate key; tested restore | The 3-2-1 rule; a catalog's persistence database is backed up with the object store; Iceberg data and metadata files are written once, so objects copied after the catalog dump cover it | Aligned † | None |
| 0011 Authentication | OIDC through an external identity provider, `(iss, sub)` as identity, deny by default | OpenID Connect Core 1.0 (`sub` is unique only within its issuer, hence `(iss, sub)`); SaaS data tools delegate sign-in to an identity provider | Aligned † | None |
| 0012 Pipeline definitions | Files in git as source of truth; GUI edits are change sets with machine checks, review and apply; time-limited elevation | dbt Cloud's IDE and Dagster+'s branch deployments commit to git and review in pull requests; GitHub's sudo mode and privileged-access management for elevation | Aligned † | None |
| 0013 dbt v2 with DuckDB | dbt-oss 2.0.15, DuckDB's own library as driver, incremental models only, full refresh ignored | dbt's `table` materialization; on Iceberg, the Spark and Trino adapters rebuild with `CREATE OR REPLACE TABLE`, which keeps the table's UUID and history | Divergent by necessity: DuckDB 2.0.1's `iceberg` extension has no `CREATE OR REPLACE`, and dbt's fallback (a temporary table renamed over the old one) gives a new UUID on every run | Note added to point 4: the incremental models keep what vendors keep (same table, history continued); kept until the writer offers an atomic replace |
| 0014 dbt and dlt extractors | Read `manifest.json`, `run_results.json` and dlt's load report and schema; OpenLineage later | DataHub's and OpenMetadata's dbt ingestion read the same dbt artifacts; OpenLineage `dbt-ol` wraps the dbt command | Aligned † (artifact ingestion is the catalog vendors' way) | None |
| 0015 Run provenance | Bronze: the writer records the snapshots of each load; Silver and Gold: snapshots matched to dbt's execute windows; OpenLineage mapping fixed now, export later | Engines write their run or query ID into each Iceberg snapshot summary: Spark `spark.app.id` (Iceberg documentation), Trino `trino_query_id`, Flink `flink.job-id`. OpenLineage's Spark integration names Iceberg REST tables by storage location with a catalog `TABLE` symlink | The timing rule diverges, because neither pinned writer can record a run ID per commit (dlt 1.33.0 sets table properties only at creation; DuckDB 2.0.1 documents no commit property). The OpenLineage dataset naming in point 8 described only the symlink | Point 8 corrected to OpenLineage's naming (ADR-0007 amendment); "Replacement path" names the vendor pattern as the target and the pinned writers' gap |

## What stays the project's own, and why

- **ADR-0015's timing rule** for Silver and Gold provenance, until dlt or DuckDB can write a run ID into a snapshot summary. Asking upstream for that is public communication and waits for the founder.
- **ADR-0013's incremental-only models**, until DuckDB's `iceberg` extension can replace a table's contents atomically.
- **ADR-0009's checker**, which has no vendor counterpart.
- **ADR-0016 decision 7's commit records** (on `main`), derived from the data files that each snapshot added, for the same reason as ADR-0015's timing rule: the vendor pattern is the load's ID in the snapshot summary, which dlt 1.33.0 cannot write. The rest of ADR-0016 was aligned in #68 (Databricks AUTO CDC, a full load at a mode switch).

## Evidence

- Sources: Unity Catalog API documentation (tables, `table_id`); OpenMetadata API reference (tables, `id` and `fullyQualifiedName`); OpenLineage naming conventions (version 1.56.0, openlineage.io/docs/spec/naming); OpenLineage issue 5100 (Spark's symlink name for REST catalogs); Iceberg documentation, "Spark queries", inspecting snapshots (`spark.app.id` in the summary); an Iceberg issue showing Trino's `trino_query_id` in a summary; Flink's `flink.job-id` in snapshot summaries; DuckDB 2.0 documentation, "Writing to Iceberg" (supported operations) and "Iceberg functions"; dlt documentation, Iceberg destination, table properties.
- No code changed; `pre-commit` hooks pass.

## Waiting on the founder

- Review the three amendments (ADR-0007 section 4, ADR-0013 point 4, ADR-0015 points 8 and "Replacement path").
- Whether to ask dlt and DuckDB upstream for per-commit snapshot properties (public communication).
