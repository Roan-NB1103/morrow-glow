# W7: Dagster assets (webserver loopback only)

- Date: 2026-12-13
- PR: [#48](https://github.com/Roan-NB1103/morrow-glow/pull/48) (draft), branch `claude/m2-dagster-assets`, from `main` (independent)
- Milestone: M2 (approved), roadmap W7, second deliverable ("Dagster assets (webserver loopback only)"; exit criterion "Asset graph reflects actual runs, not hand-authored mock edges")
- Decision records: [ADR-0012](../adr/0012-gui-editable-pipeline-definitions.md) (assets from Components; `demo/dagster/` layout; version, license and telemetry verified at pinning, done here). No new ADR: the security choices below are proposals for the founder.

## Acceptance test

1. The Dagster definitions come from a Component (`defs.yaml`), not from hand-written assets; `dg check defs` passes with no network.
2. The webserver is published on `127.0.0.1` only and holds no secret; the dbt runs happen in a separate code location that holds the writer's secrets.
3. The asset graph that the webserver serves equals what dbt's manifest declares (assets, dependency edges, one check per test), compared by a checker that derives the graph from the manifest independently.
4. A run of every asset succeeds; every model's latest materialization and every check comes from that run; Silver and Gold equal the landing files and the generator's ground truth; a repeat run changes nothing.
5. Dagster, the dg CLI and dbt contact nothing outside the stack, and the UI loads nothing from another origin, with the telemetry switches set.
6. Versions, licenses and known vulnerabilities of every pinned package are recorded.

## Result

All six hold. `demo/dagster/tests/integration.sh`: **64 checks, all passed** (2026-12-13, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root). Output of the last run below; it reused the package directories that the run before it had installed afresh and checked against the recorded hashes (`ok - Dagster packages installed: every file matches requirements.txt's hashes`), so that check is not in it.

- Dagster 1.13.33, dagster-webserver 1.13.33, dagster-dbt 0.29.33, dagster-dg-cli 1.13.33, with dbt-oss 2.0.15: 112 distributions pinned with hashes (108 on Linux), all Apache-2.0, MIT, BSD, ISC, PSF-2.0, MIT-0 or MPL-2.0 (file-level). PyPI lists vulnerabilities only for orjson 3.13.0 (below).
- 21 assets (14 dbt models, 7 Bronze sources as external assets), 22 dependency edges and 116 asset checks, all from the manifest. A run of every asset takes about 15 s for the small configuration.
- `dagster-dbt` works with dbt-oss 2.0.15 although it treats every dbt 2.x as "Fusion" (`is_fusion`, major version >= 2).

## Findings (measured 2026-12-13)

1. **The webserver has no authentication and needs no mutation in the demo.** **Applied:** it runs with `--read-only`; every mutation is refused in each of the four request forms its GraphQL endpoint parses (checked); runs are launched with `scripts/dagster.sh launch` in the code location. Reading stays open to whoever reaches the loopback port (README, "Security").
2. **Telemetry in the user's browser (telemetry inventory F5).** At defaults the UI loads `https://dagster.io/oss-telemetry.js`; with `telemetry: enabled: false` it requests nothing but the webserver (headless Chromium, both settings). F5 is fixed; the end-to-end test checks it.
3. **The dg CLI checks PyPI for updates** unless `DAGSTER_DG_UPDATE_CHECK_ENABLED=false` (source `dagster_dg_core/context.py`); set in Compose.
4. **dagster-dbt requires orjson 3.13.0**, which has four published advisories without a fix (PYSEC-2026-4403 to -4406). dagster-dbt calls only `orjson.loads` on dbt's own output in the code location: the two `dumps` advisories and the released-`memoryview` one are not on that path; the key-hash collision needs control over dbt's output keys, i.e. over the dbt project, whose editors can already run code there. Installed as required; acceptance is the founder's decision.
5. **dagster-dbt keeps a copy of the dbt project as its state.** If `profiles.yml` were inside the project directory, the copy would hold the secrets (seen in a first try with a placeholder profile). The demo writes the profile outside it; the test checks that the copy has none.
6. **The dg CLI brings 29 packages**, among them the Dagster+ CLI (`dagster-cloud-cli`), GitPython and github3.py. `dagster definitions validate` would validate without it.

## Evidence

```text
# Dagster test project mg-dagster-22568
ok - dg check defs passes with no network; dagster-dbt's copy of the dbt project has no profiles.yml
ok - Playground stack, then the code location and the read-only webserver (scripts/dagster.sh up) start (33 s)
ok - Bronze: all 9 days loaded
ok - the webserver is published on 127.0.0.1:13050 only
ok - the webserver has no secret, no dbt project and no definitions; only the code location has the writer's secret
ok - the webserver shows 21 assets; the manifest declares 14 models and 7 sources
ok - every dependency edge (22) is one that the manifest declares, and none is missing
ok - models are materializable assets; Bronze sources are external assets that Dagster does not run
ok - each of the manifest's 116 tests is an asset check on the model it tests
ok - run 5956d26b-db83-49db-a045-ae470bf38fd0 succeeded in 14 s
ok - the latest materialization of each of the 14 models is from this run
ok - all 116 asset checks (dbt tests) ran in this run and passed (116)
ok - silver.stores: one row per key, 3 keys as in the landing files (3 rows)
ok - silver.stores: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.products: one row per key, 8 keys as in the landing files (9 rows)
ok - silver.products: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.customers: one row per key, 21 keys as in the landing files (40 rows)
ok - silver.customers: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.orders: one row per key, 91 keys as in the landing files (259 rows)
ok - silver.orders: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.order_items: one row per key, 163 keys as in the landing files (187 rows)
ok - silver.order_items: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.payments: one row per key, 118 keys as in the landing files (133 rows)
ok - silver.payments: every row is the latest version by updated_at, all columns and provenance equal
ok - silver.returns: one row per key, 13 keys as in the landing files (13 rows)
ok - silver.returns: every row is the latest version by updated_at, all columns and provenance equal
ok - all 18 late-arriving orders are in silver.orders
ok - row counts equal the ground truth's distinct keys per table [('customers', 21), ('order_items', 163), ('orders', 91), ('payments', 118), ('products', 8), ('returns', 13), ('stores', 3)]
# ground truth: duplicate rows in Bronze [('order_items', 24), ('orders', 31), ('payments', 15)], late arrivals 18
ok - latest order status counts equal the ground truth {'cancelled': 11, 'delivered': 54, 'placed': 8, 'shipped': 18}
ok - late-arriving orders in the landing files equal the ground truth (18)
ok - payment, refund and net totals equal the ground truth {'payments_total': '5934.30', 'refunds_total': '995.75', 'net_total': '4938.55'}
ok - price change fixture: P0001 lists its new price 29.68
ok - SCD2 fixture: C000001 is in its new segment gold (latest state)
ok - silver.customer_versions: 40 rows, the keys computed from the landing files
ok - silver.customer_versions: every column equal (0 rows differ)
ok - gold.dim_date: 10 rows, the keys computed from the landing files
ok - gold.dim_date: every column equal (0 rows differ)
ok - gold.dim_store: 3 rows, the keys computed from the landing files
ok - gold.dim_store: every column equal (0 rows differ)
ok - gold.dim_product: 8 rows, the keys computed from the landing files
ok - gold.dim_product: every column equal (0 rows differ)
ok - gold.dim_customer_scd2: 40 rows, the keys computed from the landing files
ok - gold.dim_customer_scd2: every column equal (0 rows differ)
ok - gold.fct_order_items: 163 rows, the keys computed from the landing files
ok - gold.fct_order_items: every column equal (0 rows differ)
ok - gold.fct_payments: 118 rows, the keys computed from the landing files
ok - gold.fct_payments: every column equal (0 rows differ)
# order lines whose local date differs from their UTC date: 16
ok - Gold row counts equal the ground truth {'fct_order_items': 163, 'fct_payments': 118, 'current customer versions': 21}
ok - net amount received (sum of fct_payments.signed_amount) equals the ground truth 4938.55
ok - the time zone case is exercised: some order lines have a local date other than the UTC date
ok - SCD2 fixture: C000001 has two versions, standard until 2026-03-31T12:00:00Z and gold (current) from then on
ok - SCD2 fixture: the lines of order O00000033 (scd2_before) resolve to the standard version
ok - SCD2 fixture: the lines of order O00000043 (scd2_after) resolve to the gold version
ok - price change fixture: P0001 lines carry the price at order time (4 at 26.99, 16 at 29.68)
ok - a second run with no new Bronze rows succeeds and leaves every Silver and Gold row as it was
ok - the webserver refuses to launch a run (POST with JSON): UnauthorizedError
ok - the webserver refuses to launch a run (POST with application/graphql): UnauthorizedError
ok - the webserver refuses to launch a run (GET): UnauthorizedError
ok - the webserver refuses to launch a run (form POST): UnauthorizedError
ok - the UI draws the asset graph in a browser and requests nothing from another origin
# DNS names looked up by dagster-code: dagster-code polaris rustfs
# DNS names looked up by dagster-webserver: dagster-code
ok - the code location looks up only polaris, rustfs and itself; the webserver only the code location
ok - neither container opens a connection outside the stack network: no telemetry, no update check
ok - no secret value in any output, log, the code location's 1426 files outside its profile or the instance's 11 files
ok - after scripts/dagster.sh stop and up, the webserver still shows both runs, the latest materializations and checks
# all checks passed
```

Other commands run:

- Browser check of F5: a webserver with an empty workspace, `--read-only`, once with an empty `dagster.yaml` and once with `telemetry: enabled: false`; headless Chromium on `/asset-groups` recorded `["http://127.0.0.1:13077","https://dagster.io/oss-telemetry.js"]` and `["http://127.0.0.1:13077"]`.
- `python3 tools/license_watch.py` and `--online`: 33 entries, 0 failures, 0 warnings.
- PyPI JSON API, `/pypi/<name>/<version>/json` for all 111 pinned PyPI packages: vulnerabilities only for orjson 3.13.0.
- `ruff check` and `ruff format --check` (demo/ruff.toml) on `demo/dagster/`: clean.

## Not in this PR

- `demo/README.md` still lists `dagster/` as planned: that row is next to the dbt row, which #44 and #45 change, so it is updated in the milestone gate PR to keep this PR conflict-free.
- The daemon (schedules, sensors, queued runs, retries) and a run-concurrency limit: next deliverable, "run/failure/retry".
- The dlt ingestion as assets with the same `bronze/raw_*` keys: deliverable "dbt/dlt metadata extractors".
- arm64: hashes recorded, nothing run.

## Waiting on the founder

1. **The webserver's exposure (finding 1).** Options: (a) keep `--read-only` and launch runs from the code location (this PR); (b) authentication in front of the webserver with the control plane's gateway (W10), so the UI can launch runs again (a new component: an ADR and a security review). Recommendation: (a) now, (b) at W10.
2. **orjson 3.13.0 in the code location (finding 4):** accept with the exposure above, or wait for a fixed release.
3. The usual review and merge of this PR.

## Next

- W7 "run/failure/retry": the daemon with a queued run coordinator (one run at a time), a failure fixture (a failing dbt test and a killed run) and retries, checked end to end.
