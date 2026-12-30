# 2026-12-30: the SQL editor's page

- PR: not opened yet
- Summary: the web app gets `/editor` (ADR-0024): write and run SQL, see a table or a chart, save the query as a dbt model, run the model or the whole pipeline, and see its table. `config/defaults.env` carries the same new lines as the editor service's branch.
- Needs: the Control Plane's routes (`/api/v1/query`, `/api/v1/models`, `model` on `/api/v1/runs`) and the `model-editor` service. Without them the page opens with the error state.
- Dark display: every page now follows the system's light or dark setting. Before, all pages were light only. It is a commit of its own.
- Dependencies: CodeMirror 6, 17 npm packages, all MIT; six are named in `package.json`.
- Evidence: `cargo test` in `apps/web` (faked Control Plane), and a browser run of the built app against a fake Control Plane at desktop and phone width, light and dark. Not run: the page against the real Control Plane and editor service.
- Rollback: revert.
- After the spec PR merges: mark the editor's rows in `interfaces.md` (IF-WEB) as implemented and add ADR-0024 to `project:ScreenEditor`.
- Waits on the founder: review.
