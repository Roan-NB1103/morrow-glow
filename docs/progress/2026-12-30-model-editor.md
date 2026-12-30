# 2026-12-30: the Model editor

- PR: (added after opening)
- Summary: a person writes SQL on the screen, runs it, sees a table or a chart, saves it as a dbt model, and runs that model or the whole pipeline ([ADR-0024](../adr/0024-sql-editor.md)). One PR for the service (`demo/dbt/editor`), the Control Plane's routes, the page and the end-to-end test. It also records the re-plan of 2026-12-30 (`ROADMAP_16_WEEKS.md`) and ADR-0026, whose code is the next PR.
- Leaving a page stops nothing: a bar on every page shows runs and saves in progress and keeps those that ended until the person closes them. Only *Cancel* stops a run.
- Also changed: every page follows the system's light or dark setting; the side of the lineage graph with more to see fades out; the Ontology page is not in the menu.
- Dependencies: CodeMirror 6, 17 npm packages, all MIT; six are named in `package.json`.

## Evidence (2026-12-30)

- `demo/dagster/tests/integration.sh`: 302 checks, on the service's code before the last merge of `main`.
- A browser on the real stack: query, chart, warnings, refusals, `CREATE TABLE … AS`, save, a run alone twice (115 rows and 842,428.28 both times, equal to the typed SQL), the whole pipeline, catalog, lineage; the same pages in the dark display.
- Leaving, on the real stack: during a save (9 s; the next page opens at once), during a run, a page load during a run, a save that fails after its page was left, *Cancel* while a run is queued, starting and running, delete.
- Interrupted builds on a table of 3.47 million rows: readers saw all the old rows or all the new ones, never none.

## Found by this walk, and fixed

- *Cancel* did nothing while a run was starting, and the page said that it had been requested: Dagster refuses to interrupt a `STARTING` run.
- A model whose save was not loaded by the orchestrator could not run until it was saved again.
- The web framework stopped a request after 30 s, a save may take longer.
- The backup test looked for a mark of four bytes in encrypted data, which can occur by chance (fixed in PR #184).

## Known limits

- The backup does not hold the saved models yet (`user-models`); needed before v0.1.0.
- The text of a save that failed is kept in the tab, not after a reload.
- A build that is interrupted leaves one to three data files that no table uses; table maintenance is a later step.
- Phone width is not a goal before v1.0.0. The front end has no component tests (no test runner in `apps/web`).

- Rollback: revert; the tables of saved models stay in the lakehouse.
- Waits on the founder: review, and the decisions in ADR-0024 and ADR-0026.
