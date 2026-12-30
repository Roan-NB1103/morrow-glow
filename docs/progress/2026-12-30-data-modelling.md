# 2026-12-30: data modelling on the screen

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/188
- Summary: a person makes their own Silver table from Bronze and their own pipeline in the browser, and runs both ([ADR-0026](../adr/0026-data-modelling-on-the-screen.md)). "New Silver table" writes SQL that keeps the newest version of each row; the save asks for the key, refuses a repeated, empty or computed one, and says how the rows compare with Bronze. A pipeline is a name and the tables to bring up to date; the schedule is greyed out until v1.0.0.
- Also changed: the backup holds the saved models, their keys and the pipelines; the dbt models are made again from them after a restore.
- No new dependency.

## Evidence (2026-12-30)

- `control-plane.sh` on the real stack: 46 checks. New: a drafted Silver table is saved with its key, a repeated key is refused, an own pipeline builds 1 table, and 9 when it loads new data, the rows equal the project's, and a table that a pipeline names cannot be deleted.
- `backup-restore.sh`: 34 checks, with the saved models in the archive and with an empty volume.
- `demo/dagster/tests/integration.sh`: 302 checks. 3 failed in the whole run because they expected the answers without the new fields; the editor's part passed after they were corrected, the rest did not run again.
- Unit and route tests: 206 in the root workspace, 52 in `apps/web`; 47 of the editor, 39 of the archive.
- A browser on the running demo, light and dark: draft, wrong key, save, build, compare with `silver.orders` (0 rows differ), a Gold table on it, a pipeline without and with loading (2 and 10 tables), *Cancel* on its page, a used name, a computed key, typing while a draft is made, a start that fails after the page was left.
- Not run by hand: the smoke test and `one-command.sh` (CI runs the smoke test).

## Found on the running demo, and fixed

- A restored volume could not be written, because Docker gives an empty volume the owner of the image's directory again.
- The pipeline's name replaced the product's name on its page, and "Last run" of the retail daily load showed runs of one table.

## Independent review (`AGENTS.md` 3.8), and what changed

Support for the claims as the reviewer rated them, before the fixes: the SQL cannot leave its check 95%, a crafted backup does no harm 60%, a pipeline builds exactly its tables 80%, the page loses nothing 50%, a wrong key is always refused and a draft always right 50%, no simpler design 80%.

- The backup failed when nothing was saved yet.
- A crafted file in a backup could stop the editor's start; now the restore refuses what the editor could not have written, and the editor skips a file it cannot read.
- A key made by the SQL (`row_number() … as order_id`) was accepted when its values happen to exist in Bronze. The SQL itself is checked now.
- A new pipeline with a used name replaced the old one; text typed while a draft was made was lost; a refused *Cancel* and a failed start after leaving were not shown; an answer that came late moved the person back to the page.
- A repeated request to start a pipeline that was deleted meanwhile got an error, not its run.
- A draft of a table without a time column says that the last loaded row counts as the newest.

## Known limits

Of the 12 findings 9 are fixed and 3 in part. What is left: the pipeline form does not ask before it is left; a delete without a time in a change log is not seen (the ingestion refuses one today); a crafted backup can hold a pipeline named like one of the project, which is listed twice and cannot be deleted on the page. The others are in "Limits" of the ADR.

## Waits on the founder

- Review and merge of the PR.
