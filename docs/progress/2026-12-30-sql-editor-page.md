# 2026-12-30: the model editor's page

- PR: not opened yet
- Summary: the web app gets the **Model editor** (`/editor`, ADR-0024; named so because the founder found "Editor" unclear): write and run SQL, see a table or a chart, save the query as a dbt model, run the model or the whole pipeline, and see its table. `config/defaults.env` carries the same new lines as the editor service's branch.
- Tables: a list by schema with columns, completion to the full name, and warnings with a button that writes the schema in. A table is its schema and its name everywhere, tested with the same name in two schemas; no name prefix is assumed. The first query and the example come from a built Gold table with a date and an amount, when there is one.
- Saving asks only for the name: the schema and the tables it reads come from the query's answer, and a text that has not run since it changed is run first. SQL that cannot be saved shows the service's reason instead of the form.
- Bronze: the table list says what it holds, and a query that reads it gets a caution about its numbers with a button for the Silver table, never part of "Write all".
- After a walk on the real stack: the lists say what they are ("Tables", "dbt models"); before the first load the page says that no table is built and links to Pipelines; a list of completions that was still on its way no longer opens over the save dialog.
- Lineage: the side of the graph with more to see fades out. It is a commit of its own.
- Needs: the Control Plane's routes (`/api/v1/query`, `/api/v1/tables`, `/api/v1/models/{schema}/{name}`, `model` on `/api/v1/runs`) and the `model-editor` service. Without them the page opens with the error state.
- Dark display: every page now follows the system's light or dark setting. Before, all pages were light only. It is a commit of its own.
- Dependencies: CodeMirror 6, 17 npm packages, all MIT; six are named in `package.json`.
- Evidence: `cargo test` in `apps/web` (faked Control Plane), and a browser run of the built app against a fake Control Plane at desktop and phone width, light and dark (its messages copied from the editor service's branch). The functions for names, places and completion were checked by a script outside the repository: `apps/web` has no front-end test runner yet. A walk on the real stack ran before the last changes (names, first-load note, example, completion, lineage); those were checked against the fake Control Plane only.
- Rollback: revert.
- After the spec PR merges: mark the editor's rows in `interfaces.md` (IF-WEB) as implemented and add ADR-0024 to `project:ScreenEditor`.
- Waits on the founder: review.
