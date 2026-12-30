# 2026-12-30: data modelling on the screen

- PR: PR_LINK
- Summary: a person makes their own Silver table from Bronze and their own pipeline in the browser, and runs both ([ADR-0026](../adr/0026-data-modelling-on-the-screen.md)). "New Silver table" writes SQL that keeps the newest version of each row; the save asks for the key, refuses a repeated, empty or computed one, and says how the rows compare with Bronze. A pipeline is a name and the tables to bring up to date; the schedule is greyed out until v1.0.0.
- Also changed: the backup holds the saved models, their keys and the pipelines; the dbt models are made again from them after a restore.
- No new dependency.

## Evidence (2026-12-30)

EVIDENCE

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

See "Limits" in the ADR: full loads, a computed key inside a `union`, and the pipeline form, which does not ask before it is left.

## Waits on the founder

- Review and merge of the PR.
