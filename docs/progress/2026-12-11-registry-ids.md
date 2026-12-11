# 2026-12-11 — Registry ID schema (M1 / W4)

- **PR:** [#20](https://github.com/Roan-NB1103/morrow-glow/pull/20) (draft), branch `claude/m1-registry-ids`, from `main`. It is independent of #17, #18 and #19. ADR number 0006 is taken by #17.
- **Milestone:** M1, roadmap W4 deliverable "registry ID schema". M1 is approved (`docs/status.md` on `main`).
- **Skipped for now:** the first W4 deliverable, "DuckDB query integration with sandbox settings". How DuckDB attaches to the catalog is part of D003 (ADR-0006, #17), which waits on the founder.

## Acceptance test

`cargo test -p morrow-glow-metadata-core`:

1. Registry IDs:
   - The text form `<prefix>_<UUID>` round-trips for every kind.
   - Only the lowercase canonical spelling parses.
   - Unknown or wrong-kind prefixes are refused.
   - A UUID that is not version 7 is refused. This includes the version 4 `table-uuid` of the Playground's `demo.events`.
2. Canonical keys:
   - Catalog, namespace, physical table, column and table version keys round-trip.
   - The test data is the Playground's real `table-uuid`.
3. Key encoding:
   - The one-level namespace `a.b` and the two levels `a`, `b` give different keys.
   - `Demo` and `demo` differ.
   - Names with `/`, `:`, `%`, spaces and non-ASCII characters round-trip.
   - Lower-case percent-encoding, bytes encoded without need, invalid UTF-8, control characters, empty levels, wrong part counts, unknown kinds and versions are refused.
   - Field ID 0, snapshot ID −1 and non-canonical numbers are refused.

Result: **19/19 pass**. `cargo clippy --workspace --all-targets -D warnings`, `cargo fmt --check` and the rest of the workspace tests (32 + 6) pass.

## What changed

| File | Change |
|---|---|
| `crates/metadata-core/` | New crate `morrow-glow-metadata-core`, without dependencies. It contains `ResourceKind` (the 16 kinds of `GRAND_DESIGN.md`), `ResourceId`, `Uuid` and `CanonicalKey` with `CatalogKey`, `NamespaceKey`, `TableKey`, `ColumnKey` and `TableVersionKey`. |
| `Cargo.toml`, `Cargo.lock` | Workspace member added. |
| `docs/adr/0007-canonical-resource-ids.md` | Proposed ADR: the ID scheme, measured Polaris behaviour, consequences and validation plan. |
| `docs/adr/0001-architecture.md` | `crates/metadata-core/` row: started. |

## Evidence: Polaris 1.9.1 behaviour behind the design

Measured on a throwaway Playground project from #19, as `root`, on 2026-12-11:

- `table-uuid` is a version 4 UUID.
- A rename within a namespace keeps it (204).
- A rename to another namespace is refused (403), because the location must lie under the destination namespace.
- A table that is dropped and created again gets a new `table-uuid`.
- Registering the same metadata file again is refused, because the location conflicts.
- Namespace levels may contain `.`; `/` is refused (400); `Demo` and `demo` are distinct.
- A table without snapshots has `current-snapshot-id` `-1`.
- PostgreSQL 18.7 `uuidv7()` returns version 7 UUIDs (`uuid_extract_version`).

## Decisions (proposed in ADR-0007)

- **Two identifiers.**
  - The registry ID is opaque: minted once by PostgreSQL `uuidv7()`, never derived from names. Links use it.
  - The canonical key is built from native IDs. Collectors match on it.
  - Display names are part of neither.
- **The physical table key includes the namespace**, as `GRAND_DESIGN.md` asks. Polaris already refuses moves across namespaces, and the namespace also separates two registrations of one metadata file in other catalogs.
- **One spelling per ID and per key.** Strict parsing means that equal resources have equal text, so text comparison and unique indexes work.
- **No project name in either form.** D001 can be decided later without rewriting stored IDs.

## Limitations and follow-ups

- No database schema yet. The Polaris collector (next W4 deliverable) adds the registry tables and their migration, and the end-to-end checks: a rename keeps the ID, a re-create gets a new one, and `demo.events` can be found by ID and by key.
- Key formats for the 11 other kinds come with the connectors that record them.
- Registry IDs differ per deployment and after a reset. Stable references across resets use the canonical key or, later, IRIs (D001).

## Waiting on the founder

- Review this PR and decide on ADR-0007 (proposed).
- D003 (ADR-0006, #17) unblocks the DuckDB query integration.
