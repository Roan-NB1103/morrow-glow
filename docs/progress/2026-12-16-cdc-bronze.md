# CDC stage 1, PR 2 (part 1): change-event columns in Bronze (ADR-0016)

- Date: 2026-12-16
- PR: [#66](https://github.com/Roan-NB1103/morrow-glow/pull/66) (draft), branch `claude/m2-cdc-bronze`, **stacked on [#65](https://github.com/Roan-NB1103/morrow-glow/pull/65)** (base `claude/m2-cdc-generator`): its tests and the end-to-end test need the generator's `[cdc]` output. Once #65 is in `main`, the base becomes `main`.
- Milestone: M2 (approved), the change data capture deliverable added before M3 by ADR-0016 decision 6
- Decision record: ADR-0016, in [#62](https://github.com/Roan-NB1103/morrow-glow/pull/62) (Proposed; every decision taken by the founder in the agent session on 2026-12-14 and 2026-12-15). This PR is the first part of item 2 of its stage-1 validation plan.

## Acceptance test

From ADR-0016's validation plan, item 2, without the record time (below):

1. The change columns pass `ingest.py`: rows of customers and products carry `_mg_op`, `_mg_seq`, `_mg_source_ts` and `_mg_tx_id` in Bronze; a batch with invalid change events is refused before anything is loaded.
2. The ingestion tests and the crash and idempotency fixtures (#38) pass, on the generator's `[cdc]` output.

**Not in this part: the record time** (when the platform recorded each change). It joins from the ADR-0015 commit record, which [#63](https://github.com/Roan-NB1103/morrow-glow/pull/63) adds to the run reports, and where Silver reads it is open (ADR-0016 item 2, options A and B). It follows on this branch once the founder has decided and #63 is in `main`; if this PR is merged before that, in a new PR.

## Design decisions

1. **The batch's manifest names the change-log tables; `bronze.toml` gets no new key.** The landing manifest is the contract between the source and Bronze, and the generator writes `cdc` only with `[cdc]`. So the same ingestion loads output with and without it, and a table is never a change log by configuration while its rows are not. ADR-0016's plan says the columns "pass `bronze.schema.json` and `ingest.py`"; the configuration schema needed no change. If the founder prefers Bronze's configuration to list the change-log tables too, that is a small addition.
2. **The source columns stay; the `_mg_*` columns are added.** Bronze keeps every source row as it arrived, and the end-to-end test compares every row with its source line. The `_mg_*` columns are the platform's shape, which a database reader (stage 2) fills from the replication stream. The cost is two duplicated columns in two tables.
3. **Values.** `_mg_op` and `_mg_seq` copy `change_op` and `change_seq`. `_mg_source_ts` copies `updated_at` (also a delete's time) and stays a string, like every timestamp in Bronze; Silver casts it. `_mg_tx_id` is the batch date: a file source has no transaction, and one batch is one delivery. It repeats `_mg_batch_date`, but keeps one shape for files and databases.
4. **Checked before anything is loaded.** `check_batch` checks the manifest's `cdc` and every row of a listed table, so `batches`, `load`, `sync` and `status` refuse such a batch as a whole, with exit 1, before dlt is imported. `rows_of` checks each row again, because it reads the file anew.
5. **Sequence numbers are unique per batch here; across batches in Silver.** Checking across batches would need a read of Bronze before each load. Silver's tests (item 3) will check uniqueness over all of Bronze.
6. **Every `_mg_*` source column is refused,** not only the four provenance names. The README already said so; the code now does.
7. **The end-to-end test runs on `small-cdc.toml`.** Its other five tables are byte-identical to `small.toml` (#65), so every earlier check still covers them, and item 5 turns `[cdc]` on for the demo anyway. The path without `cdc` is covered by the unit tests, which run the batch checks on both configurations.

## Evidence

- `python3 -m unittest discover -s demo/ingestion/tests`: 68 tests OK (48 before). `ChangeEventBatches` runs every batch check of `LandingBatches` on the `[cdc]` output, and tests the values of the change-event columns in every row against the source lines and the ground truth, the late delete, 16 invalid values, three missing columns, a sequence number used twice in one file and across two files, non-JSON and non-UTF-8 lines, 11 malformed `cdc` entries, a file changed after its check, and a manifest without `cdc`.
- Negative controls: without `row.update(event)` in `rows_of`, 2 tests fail; without the batch's sequence-number check, 2 fail; with only the old reserved names, 4 fail. Restored, all pass.
- `tests/integration.sh` on `small-cdc.toml`, as root with the packet capture, packages installed from hashes: 0 failures in 106 checks (2026-12-16). Both crashes (before and after a commit), the repeats, the three refusals and the run reports pass on the `[cdc]` output. `raw_customers` (52 rows: 25 inserts, 21 updates, 6 deletes) and `raw_products` (11 rows: 9, 1, 1) have the change-event columns as `string`, `long`, `string`, `string`, equal in every row to the source columns and the batch; the 63 sequence numbers appear once each; the late delete of `CF00003` keeps its source time and arrives in its later batch. `products/2026-04-03.jsonl`, whose only row is the product delete with empty columns, loaded without a schema change. The other five tables have no change-event column. DNS lookups only of `polaris`, `rustfs` and `catalog-gate`; no secret value in any output.
- `ruff check` and `ruff format --check` (settings in `demo/ruff.toml`): clean. `mypy --strict demo/ingestion/ingest.py`: the same 7 errors as before this change, all missing stubs for dlt and PyIceberg, which are not installed outside the container.
- `pre-commit run --all-files`: all 13 hooks passed.

## Known limitations

- No record time yet (above).
- Nothing stops a batch without `cdc` after batches with it; Silver's tests will find the empty `_mg_op`.
- Silver and Gold do not read the change-event columns yet (items 3 and 4), and `generator.toml` keeps `[cdc]` off until item 5, so the demo's output is unchanged.
- Rollback: reverting this PR removes the columns from new loads. Tables already loaded with them keep them; `reset.sh` removes the demo's data.

## Waiting on the founder

- The decision on where Silver reads the record time (ADR-0016 item 2, option A or B; the agent recommends A), before the second part of this item.
- Review and merge #65 first, then this PR.
