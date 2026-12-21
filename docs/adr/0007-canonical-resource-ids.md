# ADR-0007: Canonical resource identifiers of the registry

- Status: Accepted — the founder merged #20 on 2026-12-11 (0aed12a on `main`), which accepted it as this record proposed. Amendment proposed on 2026-12-20 ("Interchange names", alignment with vendor practice); it adds a name and changes no stored ID or key.
- Date: 2026-12-11
- Deciders: founder
- Related:
  - roadmap W4 "registry ID schema";
  - `GRAND_DESIGN.md`, "Canonical resource graph";
  - ADR-0001 (the `crates/metadata-core/` row and principle 2, "one identity graph");
  - ADR-0005 and D001 (namespace);
  - catalog bootstrap (#19);
  - implementation in `crates/metadata-core/`.

## Context

The control plane's registry links business ontology, execution lineage, metric definitions and physical metadata only through canonical resource IDs (ADR-0001). `GRAND_DESIGN.md` gives the following rules:

- Define versioned identifiers for 16 resource kinds, from `SourceSystem` to `DataContract`.
- Physical identity is "connector + environment + catalog + namespace + native table ID".
- **Do not join on display name alone.**
- Separate logical asset identity from version/snapshot and execution/run IDs.
- Published identifiers are permanent. Until D001 fixes an owned namespace, examples use reserved names.

The W4 acceptance test needs a table that can be found by its canonical ID. The Polaris collector (next W4 deliverable) needs to know what it is matching on.

### Measured behaviour (Polaris 1.9.1, Playground, 2026-12-11)

Measured through the Iceberg REST API as `root` on a throwaway Compose project of #19.

| Question | Result |
|---|---|
| Native table ID | Iceberg table metadata carries `table-uuid`, a version 4 UUID (`demo.events`: `2a986138-bc08-4996-a459-7c231a212055`) |
| Rename within a namespace (`POST /v1/{prefix}/tables/rename`) | 204; `table-uuid` unchanged |
| Rename to another namespace | Refused (403): the table's location must lie under the destination namespace's location |
| Drop and create again under the same name | New `table-uuid` |
| Register the same metadata file a second time in the catalog (`POST …/register`) | Refused: the location conflicts with the existing table. Other Iceberg REST catalogs may allow it, and then two entries share one `table-uuid` |
| Namespace level names | `a.b` is accepted as one level; `/` is refused (400); `Demo` and `demo` are two namespaces |
| Column identity | Iceberg field IDs (`demo.events`: 1, 2, 3) |
| Table without snapshots | `current-snapshot-id` is `-1` |
| ID minting | PostgreSQL 18.7 (the Playground's registry database) has `uuidv7()`; `uuid_extract_version` reports 7 |

## Decision

Every resource has **two identifiers**. They are implemented in `crates/metadata-core`, which has no dependencies.

### 1. Registry ID: opaque, minted once

- **What it is:** a version 7 UUID minted by the registry (PostgreSQL 18 `uuidv7()`) when the resource is first recorded. It is never derived from a name and never reused. It is the primary key in the registry and in every link between resources.
- **Text form:** `<kind prefix>_<UUID in lowercase canonical form>`, for example `tbl_01a26354-44e8-7063-aba6-d4b36bef3b24`.
  - The prefix shows the kind to people and tools, and lets the API refuse an ID of the wrong kind.
  - Only this one spelling parses.
  - A UUID that is not version 7 is refused. This catches an Iceberg `table-uuid` (version 4) used by mistake.
- **Prefixes:**

  | Kind | Prefix | Kind | Prefix |
  |---|---|---|---|
  | `SourceSystem` | `src` | `JobRun` | `run` |
  | `Catalog` | `cat` | `BusinessEntity` | `bent` |
  | `Namespace` | `ns` | `BusinessRelationship` | `brel` |
  | `PhysicalTable` | `tbl` | `SemanticMetric` | `metric` |
  | `Column` | `col` | `Policy` | `policy` |
  | `TableVersion` | `tver` | `Owner` | `owner` |
  | `DbtModel` | `dbtm` | `DataContract` | `contract` |
  | `DltPipeline` | `dltp` | | |
  | `DagsterAsset` | `dasset` | | |

### 2. Canonical key: identity in the source system

- **What it is:** the resource's identity built from native identifiers. Collectors use it to find the registry entry for what they observe. The registry keeps it unique (one registry ID per key).
- **Text form:** `<kind name>:v1:<path>`. The `v1` tag lets the format change later without ambiguity.
- **Paths:**

  | Kind | Path | Identity |
  |---|---|---|
  | `catalog` | `<environment>/<connector>/<catalog>` | The deployment's environment (Playground: `playground`), the connector instance that reads the catalog (`polaris`), the catalog name |
  | `namespace` | catalog path `/<level>.<level>…` | Namespace levels, outermost first. Iceberg has no namespace UUID, and Iceberg REST has no namespace rename |
  | `physical-table` | namespace path `/<table-uuid>` | Iceberg `table-uuid`. The name is not part of the key: a rename keeps the key, and a drop and re-create gets a new one |
  | `column` | table path `/<field-id>` | Iceberg field ID, a positive integer. It survives renames and reordering |
  | `table-version` | table path `/<snapshot-id>` | Iceberg snapshot ID, a non-negative integer (`-1` means "no snapshot" and is refused) |

  Example: `physical-table:v1:playground/polaris/playground/demo/2a986138-bc08-4996-a459-7c231a212055`.
- **Encoding.**
  - Names are kept exactly, including case.
  - In the key, every UTF-8 byte other than `A–Z a–z 0–9 _ -` becomes `%` plus two upper-case hex digits. So `.`, `/` and `:` inside a name cannot be read as separators: the one-level namespace `a.b` is `a%2Eb`, and the two levels `a`, `b` are `a.b`.
  - Decoding refuses lower-case hex and bytes encoded without need, so one key has one spelling.
  - A name must be non-empty, at most 1024 bytes and free of control characters. Polaris uses U+001F to separate namespace levels in URLs.
- **Other kinds:** the remaining 11 kinds get their key formats with the connector or feature that first records them, in the same `<kind name>:v1:` form.
  - `DbtModel`: the `unique_id` from `manifest.json`, scoped by environment and project.
  - `DagsterAsset`: the asset key.
  - `JobRun`: the upstream run ID.
  - `SemanticMetric`, `BusinessEntity` and `BusinessRelationship`: their IRIs once D001 fixes the namespace.

### 3. What the registry stores

This is for the collector deliverable, which adds the schema and its migration.

- One row per resource: registry ID (`uuid`, `DEFAULT uuidv7()`), kind, canonical key (unique), and current display locator (catalog, namespace and table name as last observed).
- Also per row: first-seen and last-seen timestamps, source version and provenance.
- A rename updates the locator, not the ID. A key that disappears is marked missing, not deleted, so links and history keep their target.
- Links between resources use registry IDs. Versions and runs are their own resources (`tver_…`, `run_…`) linked to the asset (`has_version`), as `GRAND_DESIGN.md` requires.

### 4. Interchange names (amendment proposed 2026-12-20)

The registry ID and the canonical key are this project's own. Where a resource leaves the project (lineage export, another catalog tool), it is named as the open standard names it, and that name is stored next to the locator; it is never the join key.

- **Comparison with vendor products** (public documentation, read 2026-12-20). The two-identifier model matches theirs: Unity Catalog keeps a `table_id` (UUID) beside the full table name (its API documentation, tables), OpenMetadata an entity `id` (UUID) beside its `fullyQualifiedName` (its API reference, tables), and Iceberg itself a `table-uuid` that survives a rename. They look tables up by name and keep the UUID to tell a re-created table apart. This record keys on the UUID, as `GRAND_DESIGN.md` requires ("do not join on display name alone"), and keeps the name as the locator, so both lookups work.
- **OpenLineage dataset name** ([naming spec](https://openlineage.io/docs/spec/naming), version 1.56.0; it has no row for Iceberg REST catalogs, so the producers' practice is followed). OpenLineage's Spark integration names an Iceberg table in a REST catalog by its storage location (namespace `s3://{bucket}`, name the table's path) and adds a `TABLE` symlink whose namespace is the catalog's REST URI. Its symlink name is `{namespace}.{table}` today, which collides when several catalogs share one REST URI, as Polaris's catalogs do; OpenLineage issue 5100 reports this and proposes `{catalog}.{namespace}.{table}`, the form OpenLineage already uses for Unity Catalog symlinks. This project uses the catalog-qualified form, because one Polaris serves several catalogs. Example for `bronze.raw_orders` in the Playground: the dataset is the path of its `location` (under `s3://warehouse/playground/bronze/`) in namespace `s3://warehouse`, and the symlink is `playground.bronze.raw_orders` in the catalog URI's namespace.
- **Not adopted:** DataHub URNs. DataHub reads OpenLineage events and builds its URNs from them, so emitting OpenLineage covers it.

### Not depending on D001

Neither form contains the project name or a domain, so D001 can be decided later without changing stored IDs. IRIs for ontology and metric resources come from the namespace that D001 fixes. They are a separate, published form that maps to registry IDs.

## Upstream verification

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| Version / image digest | Polaris 1.9.1 and PostgreSQL 18.7 as pinned in `deployments/compose/compose.yaml`; no new dependency (the crate has none) | `Cargo.toml` of the crate; measurements above, 2026-12-11 |
| License (SPDX) | No new third-party code. The Iceberg table spec (Apache-2.0) is followed for `table-uuid`, field IDs and snapshot IDs | — |
| Telemetry / phone-home defaults | None (no code that does I/O) | — |
| Default credentials / bindings | None | — |
| Security notices | None. IDs are not secrets, and nothing depends on them being unguessable: authorization is checked per call (`GRAND_DESIGN.md` §4) | — |

## Consequences

- **Positive:**
  - Renames do not break links, and a re-created table is never mistaken for the old one.
  - A collector can compute a key from what it observes and find the registry entry without any name matching.
  - The text forms say what they are, and a mix-up between kinds or with an upstream UUID is refused at parse time.
- **Negative:**
  - Registry IDs differ between deployments and after a Playground reset (they are minted). Anything that must stay stable across resets uses the canonical key or, later, the IRI.
  - A table moved across namespaces would get a new key. Polaris 1.9.1 refuses such a move today; if another catalog allows it, the move is recorded as a new table with a `derived_from` link.
  - The namespace is part of the table key, as `GRAND_DESIGN.md` asks. This also covers catalogs where the same metadata is registered twice.
- **Harder:**
  - Changing the key format needs a `v2` tag and a migration of stored keys.
  - Core types now name Iceberg concepts (`table-uuid`, field ID, snapshot ID). Iceberg is the project's table format, not an SDK, so this matches ADR-0001's rule against upstream SDKs in core crates.

## Validation plan

1. Done in this PR: `cargo test -p morrow-glow-metadata-core` (19 tests). They cover:
   - round trips of every key kind with the Playground's real `table-uuid`;
   - `a.b` versus two levels, case kept, and non-ASCII names;
   - the canonical spelling only;
   - refusal of version 4 UUIDs as registry IDs and of out-of-range field and snapshot IDs.
2. Polaris collector (W4):
   - The registry schema stores keys and IDs as above.
   - A rename keeps the registry ID, and a drop and re-create gets a new one, measured against the Playground.
   - `demo.events` can be found by its registry ID and by its canonical key.
3. Before the first tagged release: D001 fixes the IRI namespace. This ADR becomes Accepted once (2) passes.

## Replacement path

The registry ID is an opaque UUID, so any store that keeps 128-bit keys can hold it. The canonical key is versioned text, so a new format (`v2`) can coexist with the old one while a migration rewrites stored keys. If Iceberg is replaced as the table format, `physical-table` keys of the new format use that format's native table ID under the same scheme.
