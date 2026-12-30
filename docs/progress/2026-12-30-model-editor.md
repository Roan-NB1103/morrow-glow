# 2026-12-30: the Model editor

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/187
- Summary: a person writes SQL on the screen, runs it, sees a table or a chart, saves it as a dbt model, and runs that model or the whole pipeline ([ADR-0024](../adr/0024-sql-editor.md)). One PR for the service (`demo/dbt/editor`), the Control Plane's routes, the page and the end-to-end test. It also records the re-plan of 2026-12-30 (`ROADMAP_16_WEEKS.md`) and ADR-0026, whose code is the next PR.
- Leaving a page stops nothing: a bar on every page shows runs and saves in progress and keeps those that ended until the person closes them. Only *Cancel* stops a run.
- Also changed: every page follows the system's light or dark setting; the side of the lineage graph with more to see fades out; the Ontology page is not in the menu.
- Dependencies: CodeMirror 6, 17 npm packages, all MIT; six are named in `package.json`.

## Evidence (2026-12-30)

- `demo/dagster/tests/integration.sh`: 302 checks, and `deployments/compose/tests/control-plane.sh`: 40 checks, both with the review's fixes.
- Unit and route tests: 201 in the root workspace, 49 in `apps/web`; 36 of the editor's SQL rules with the image's DuckDB.
- Not run here: the smoke test and `one-command.sh`.
- A browser on the real stack: query, chart, warnings, refusals, `CREATE TABLE … AS`, save, a run alone twice (115 rows and 842,428.28 both times, equal to the typed SQL), the whole pipeline, catalog, lineage; the same pages in the dark display.
- Leaving, on the real stack: during a save (9 s; the next page opens at once), during a run, a page load during a run, a save that fails after its page was left, *Cancel* while a run is queued, starting and running, delete.
- Interrupted builds on a table of 3.47 million rows: readers saw all the old rows or all the new ones, never none.

## Found by this walk, and fixed

- *Cancel* did nothing while a run was starting, and the page said that it had been requested: Dagster refuses to interrupt a `STARTING` run. The first fix (Dagster's mark) was wrong too, see below.
- A model whose save was not loaded by the orchestrator could not run until it was saved again.
- The web framework stopped a request after 30 s, a save may take longer.
- The backup test looked for a mark of four bytes in encrypted data, which can occur by chance (fixed in PR #184).

## Independent review (`AGENTS.md` 3.8), and what changed

Support for the claims as the reviewer rated them, before the fixes: the editor only reads 90%, the model means what the SQL says 90%, a load never breaks a run 65%, nothing is lost by leaving 35%, *Cancel* works 15%.

- *Cancel* late in the start answered "Canceled" while the run went on and wrote its table (7 of 7 tries). Now the Control Plane asks until the run stops: 10 moments between 0 and 7.5 s, all canceled, nothing written; `control-plane.sh` keeps three of them.
- An SQL whose save failed could be lost in four ways, and opening it during another save could save it under the other model's name. Now it is opened as not saved, kept in the tab across reloads, and opened only when no save is under way. A run that did not start is reported on the next page.
- A client that disconnected released the lock during a load; a run that started during a save could be ended by the load. Both closed, with tests.
- A saved model may no longer use macros that hide a query of the session (`pg_sleep`, `get_block_size`, `format_type`); names are compared as DuckDB compares them; a template mark inside a value is an error, no longer removed in silence.

Not reproduced by the review: a way to write, to read a secret or to reach a file or a host from the editor or a saved model.

## Known limits

- The backup does not hold the saved models yet (`user-models`); needed before v0.1.0.
- The text of a save that failed is kept until the tab is closed.
- A build that is interrupted leaves one to three data files that no table uses; table maintenance is a later step.
- Phone width is not a goal before v1.0.0. The front end has no component tests (no test runner in `apps/web`).

- Rollback: revert; the tables of saved models stay in the lakehouse.
- Waits on the founder: review, and the decisions in ADR-0024 and ADR-0026.
