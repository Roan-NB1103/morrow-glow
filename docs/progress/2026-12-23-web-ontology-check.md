# 2026-12-23: Ontology screen shows the catalog check

Stacked on the frame guide (#110); reads the check of #111.

- Under the ontology's header, one line sums up the check against the newest dbt run (tables and columns found, missing, unchecked).
- The chosen class's table and each mapped column carry "in catalog", "not in catalog" or "unchecked" in the reserved good and critical colors beside the word; a missing or unchecked column shows its reason and table. The class tree marks a missing table with a red dot.
- Fields are optional, so the page also works against a Control Plane without #111.

Evidence: web `cargo test` 15 passed; `vp check`, `vp build` clean. Playwright with #111's Control Plane and the real Open Ontologies v2.2.0, desktop and iPhone 15: "tables 7 found; columns 12 found, 1 unchecked", Order line's 7 columns in catalog, Order's `placedAt` unchecked with its reason. With a scratch copy of the ontology misspelling one table and one column: "tables 6 found, 1 missing; columns 10 found, 1 missing, 2 unchecked", both marked on the page. No console errors or external requests.

After #109–#111 landed: `main` brought in, and the Ontology screenshots of `docs/frame/screenshots/` retaken from `tools/frame/start.sh` with the real engine so they show the check (same sizes as #110); the guide's Ontology row names the check.
