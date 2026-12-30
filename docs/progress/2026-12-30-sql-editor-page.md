# 2026-12-30: the SQL editor's page

- PR: not opened yet
- Summary: the web app gets `/editor` (ADR-0024): write and run SQL, see a table or a chart, save the query as a dbt model in `silver` or `gold`, run the model or the whole pipeline, and see its table. `config/defaults.env` carries the same new lines as the editor service's branch.
- Tables: a list by schema with columns, completion to the full name, and warnings with a button that writes the schema in. A table is its schema and its name everywhere, tested with the same name in two schemas; no layer or name prefix is assumed. The first query and the examples come from the list of tables.
- Needs: the Control Plane's routes (`/api/v1/query`, `/api/v1/tables`, `/api/v1/models/{schema}/{name}`, `model` on `/api/v1/runs`) and the `model-editor` service. Without them the page opens with the error state.
- Dark display: every page now follows the system's light or dark setting. Before, all pages were light only. It is a commit of its own.
- Dependencies: CodeMirror 6, 17 npm packages, all MIT; six are named in `package.json`.
- Evidence: `cargo test` in `apps/web` (faked Control Plane), and a browser run of the built app against a fake Control Plane at desktop and phone width, light and dark. The functions for names, places and completion were checked by a script outside the repository: `apps/web` has no front-end test runner yet. Not run: the page against the real Control Plane and editor service.
- Rollback: revert.
- After the spec PR merges: mark the editor's rows in `interfaces.md` (IF-WEB) as implemented and add ADR-0024 to `project:ScreenEditor`.
- Waits on the founder: review.
