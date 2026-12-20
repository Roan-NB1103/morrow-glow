# W7: Bronze snapshots in the dlt run reports (ADR-0015 decision 3)

- Date: 2026-12-16
- PR: [#63](https://github.com/Roan-NB1103/morrow-glow/pull/63) (draft), branch `claude/m2-bronze-load-snapshots`, from `main`, independent of the other open PRs
- Milestone: M2 (approved), roadmap W7, deliverable "basic execution lineage/provenance" (second part: the Bronze records)
- Decision record: ADR-0015, in [#60](https://github.com/Roan-NB1103/morrow-glow/pull/60) (Proposed; the founder took its decisions in the agent session; the ADR file reaches `main` with #60). This PR implements decision 3 and validation item 6, and the input side of decision 7.

## Acceptance test

1. After each dlt load, `ingest.py` reads each target table's UUID and current snapshot through the catalog right before and right after the load, follows the parent links from the new current snapshot back to the earlier one, and writes the new snapshots into the run report (format version 2) with a confidence: `exact` for one, `ambiguous` for more or for a chain it cannot follow, `none` for none. No data file is read.
2. ADR-0015 validation item 6: on the integration test's two-phase sync, every report's snapshots equal the catalog's history, for every load and table.
3. The test-only cross-check of ADR-0015 decision 3: the reported snapshot added exactly the report's rows with the load's `_dlt_load_id`, and its parent holds none of them.
4. The dlt extractor reads versions 1 and 2, refuses version 2 snapshots that do not hold together, and passes the checked snapshots on unchanged in the `runs` relation (the linker's input, decision 7). A version 1 report gives the same bytes as before.
5. The extractor reads real version 2 reports of the demo (fixtures from a real sync).

## Design decisions (implementation details inside ADR-0015)

1. **Report format version 2, rule `dlt-load-report/v1`.** Each table entry gains `snapshots`: `rule`, `table_uuid`, `before`, `after`, `chain_complete`, `confidence` and `new` (ID, parent, commit time, operation, records added). The extractor keeps reading version 1; version 1 has no snapshots and version 2 must have them.
2. **Read through the catalog, metadata only.** The reads use the same catalog properties and principal (`mg_writer`) as the load. The "before" read is the last step before `pipeline.run`, so that nothing of `ingest.py` runs between it and the load.
3. **Confidence from the chain, not from timing.** `exact` needs a complete chain: same table UUID before and after, every parent found in the table's metadata, back to the earlier current snapshot within 64 steps. A table replaced in between, an expired snapshot or a longer chain gives `ambiguous` with every snapshot found.
4. **The extractor fails closed.** It checks that the confidence follows from the chain, that the chain links hold and run from `before` to `after`, the table UUID's form, non-negative snapshot IDs (`-1` is "no snapshot" in Iceberg metadata; the report writes `null`), Iceberg operations only, and that an `exact` snapshot added as many records as the load's rows. A report that breaks one of these is refused whole.
5. **The snapshots go into the `runs` relation unchanged.** ADR-0015 decision 7 takes them from the extractors' records; the `table-version` relations are the linker's work, not the extractor's.
6. **Real fixtures for version 2.** `connectors/dlt/tests/fixtures/demo-2026-12-16`: the same two days as the version 1 fixtures, from a separate sync with this branch's `ingest.py`. Batch, schema and per-table rows and SHA-256 are equal to the 2026-12-13 set; the schema files are byte for byte the same.

## Evidence

- `demo/ingestion/tests/integration.sh` (2026-12-16, Docker Engine 29.9.3, as root): 94 ok, 0 not ok. The new check (`tests/check_snapshots.py`, step 9c) passed 127 checks over 9 reports and 39 table loads: one `exact` snapshot per table and load, equal to the catalog's record (parent, commit time, operation, records added), following the snapshot current before the load, claimed by one report only; cross-check through `_dlt_load_id` held for each. The 4 snapshots that the two killed loads committed (2 tables each) are claimed by no report, as expected.
- `python3 -m unittest discover -s demo/ingestion/tests`: 57 OK (9 new for the snapshot records: exact, created table, two commits, none, replaced table, broken or expired chain, bounded chain, no summary, reading the table again; the existing run report tests now expect format version 2 and a refusal when the snapshots do not match the tables). ruff clean; mypy "Success: no issues found" with dlt 1.33.0 and pyiceberg from `requirements.txt`.
- `cargo test --workspace --locked`: 117 passed, 0 failed. New in `connectors/dlt`: version 2 accepted (created, none, ambiguous; snapshots in the `runs` relation), 15 refusals plus a broken chain, and the demo tests over both fixture sets with the version 2 snapshots of the real loads. The version 1 recorded outputs are unchanged.
- `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets --locked -- -D warnings`: clean. No new crate, no new Python package.
- `pre-commit run --all-files`: all 13 hooks passed.
- Fixture run: a separate `ingest.sh sync` of the small configuration gave 9 version 2 reports, every table `exact`; the stack, its volumes and the export were removed afterwards (no container or volume left).

## Known limitations

- `exact` means one new snapshot between the two reads, recorded by the writer. dlt 1.33.0 writes no run ID into Iceberg (ADR-0015, context 1), so a commit by another writer in that window gives two new snapshots and the load is `ambiguous`; a replaced table or an expired snapshot does too.
- The extractor checks but does not link: `table-version` relations, `missing` and `unattributed` wait for the linker (decision 7) and for the collector's history (decision 6, which waits on ADR-0008).
- Snapshot IDs go above 2^53. Rust and Python read them as 64-bit integers; a JavaScript reader needs `BigInt`.
- Commit times are the catalog's, in milliseconds; dlt's start and end times are the ingest container's clock. They are not compared.
- Rollback: reverting this PR makes `ingest.py` write version 1 again, but the extractor on `main` before this PR refuses the version 2 reports already in the `dlt-runs` volume (format version). `deployments/compose/scripts/reset.sh --yes`, or removing those report directories, clears them.

## Waiting on the founder

- Review and merge #60 (ADR-0015 text) and this PR, in any order. This PR refers to ADR-0015 by name, without a link, so that no link is broken while #60 is open.
