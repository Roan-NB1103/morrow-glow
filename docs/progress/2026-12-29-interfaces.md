# 2026-12-29: interface catalogue (spec first)

- PR: (link added after opening)
- Summary: `docs/architecture/interfaces.md` lists every interface, implemented and planned: our Control Plane API and web pages, and what the code relies on in dbt and dlt records, Dagster (GraphQL, code server, compute logs on S3), RustFS S3, Polaris, PostgreSQL, Open Ontologies, the Docker API subset, the CLI and the health checks, each with the test that pins it. The route tables move here from `components.md`. The founder asked for it in the agent session after a design hole in E2b part 2 (Dagster's compute-log behaviour assumed, not specified); it is the spec that #149 and #150 are reworked against.
- Evidence: a critical review (support and refutation per claim) of the first draft found five factual errors (docker-gate not yet wired, the doctor's default-credential check, an undecided bucket name, and two more) and seven missing interfaces; each was checked against the code on `main` and the Dagster source at the pinned version before it was written here. Relative links checked.
- Waits on the founder: review. Next: the document map and the knowledge-graph links (stacked on this PR).
