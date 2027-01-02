# ADR-0031: dbt's documentation site in the web UI

- Status: Proposed (2027-01-02). The link, the new tab and the generation during `up` are the founder's request of 2027-01-02; the rest is the agent's proposal and is accepted with the merge.
- Date: 2027-01-02
- Deciders: founder
- Related: ADR-0013 (dbt version), ADR-0017 (web UI: no request to another origin), ADR-0018 (people use the web UI), issue #42 (the same question for the preview; still open)

## Context

`dbt docs generate` writes a site with every model, its columns, tests, SQL and lineage. People who learn dbt should see it, but it was only reachable with a developer script. The site reads its data in the browser with DuckDB-WASM, which it loads from a public CDN (jsDelivr), and DuckDB loads two extensions from `extensions.duckdb.org`.

## Decision

1. **The menu links to the site, "dbt docs", "opens in a new tab".** The site is an application of its own that needs the whole window.
2. **It is generated before the code location is healthy**, so it is there when `morrow-glow up` returns, and again within seconds after each run and each change of a saved model. A failure is a warning in the log and is tried again: the platform starts without it (after at most a minute), and the page before stays.
3. **Everything it loads comes from the web UI.** The web build holds DuckDB-WASM 1.32.0 (the version that dbt 2.0.15 names) and the image the two extensions, checked against their SHA-256.
4. **The Control Plane reads the files and the web UI passes them on** to signed-in people only, with a Content-Security-Policy that allows this origin only. The site's one inline script moves to a file, so inline scripts stay forbidden.

## Consequences

- The image grows by about 39 MB (measured: 34.2 MB DuckDB, 0.8 MB worker, 3.8 MB extensions, 0.2 MB module). A browser loads it when the page is opened, not before.
- A new dbt version can change the page's form or the DuckDB version it expects. The script refuses a page that it does not know; the DuckDB version is compared by hand (`demo/dbt/README.md`).
- There is no lineage of single columns. The site can show it, but dbt needs its static analysis for that, and dbt-oss 2.0.15 does not include the engine (tried 2027-01-02 with `dbt compile --generate-info-schema --static-analysis strict`: a warning, and no row in `dbt.column_lineage`). The full distribution is proprietary (ADR-0013).
- The page has dbt's own look and its links to dbt Labs' products. They are links, not requests.
- `tslib`, which DuckDB-WASM's dependency apache-arrow uses, is under **0BSD**. That license was new among the packages that we ship; the founder approved it on 2027-01-02 in the agent session. It asks for nothing, not even a notice.

## Alternatives

- **Load DuckDB-WASM from jsDelivr, as dbt does.** Nothing to build, but the page would not work offline, and code of a third party would run in the signed-in origin.
- **Generate on request.** Always current, but the first click waits, and a click would start work in the code location.
- **Show it inside a page of ours.** The site's own navigation and ours would compete for the window.
