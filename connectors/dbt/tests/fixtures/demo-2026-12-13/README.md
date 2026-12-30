# dbt artifacts of two demo runs (2026-12-13)

Synthetic data only: the demo's generator (`demo/generator`, small configuration `tests/small.toml`), loaded into Bronze by `demo/ingestion` and built by dbt-oss 2.0.15 through Dagster (`demo/dagster`), on the Playground stack of `main` at d252c07.

| Directory | Dagster run | dbt invocation | What happened |
|---|---|---|---|
| `success/` | `08b728aa-6011-44d1-ad1a-0aefb68279f7` | `01a26f6d-e3e2-729b-80f9-08a1f664d0de` | `dbt build` of every asset: 14 models `success`, 116 tests and 3 unit tests `pass` |
| `failure/` | `e9e96b34-36db-4893-a195-9a6c3a584a5c` | `01a26f6f-36f5-71f8-a8c4-a2c74ec6b28e` | The fault of `demo/dagster/tests/integration.sh` step 8: the writer's write privileges cover the namespace `silver` only, so Polaris refuses commits to Gold. Silver's 8 models `success`; 5 Gold models `error`; `fct_order_items` `skipped` (it reads `dim_customer_scd2`); 53 Gold tests and 2 unit tests `skipped` |

`dagster-graph.json` is the asset graph that the Dagster webserver served in the same session (`demo/dagster/tests/check_assets.py graph`): each asset (`<schema>/<name>` for models, `<source name>/<name>` for sources) with its dependencies and checks.

## How they were taken

As `demo/dagster/tests/integration.sh` steps 1–8 do: the stack with generated secrets, `scripts/dagster.sh up`, `ingest sync` of all 9 days, `check_assets.py graph`, `scripts/dagster.sh launch` and wait; then the fault, a second launch with the daemon stopped once the run had started (no retry), and the repair. Each run's target directory in the code location (`/tmp/dagster/src/mg_dagster/defs/.local_defs_state/DbtProjectComponent__dbt__/project/target/mg_retail-<run id prefix>-<random>/`) was copied with `docker compose exec dagster-code cat`.

## Reduction

`run_results.json` and `dagster-graph.json` are as written. In each `manifest.json`, the map `macros` (dbt's and the adapter's macros; more than half of the file; the extractor does not read it) is replaced by `{}`:

```sh
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); d["macros"]={}; sys.stdout.write(json.dumps(d,separators=(",",":"),ensure_ascii=False))' original/manifest.json >manifest.json
```

Without the change, that command writes the original byte for byte (dbt-oss writes compact JSON without a final newline).

| File | SHA-256 of the original | SHA-256 here |
|---|---|---|
| `success/manifest.json` | `0b82d490f2bbbfbf54a21edc1eb10f77a91294aff3ade3d01e0bed66fecfdccd` | `53b30402532f25fcf427cb22a9c18730ef6b50ce401706b2eb7eff89817014ec` |
| `success/run_results.json` | `4ea912b59fe74eca00cff68ec28d1a6529d3cf61dbb45b754b597b5f920e4040` | same |
| `failure/manifest.json` | `fa49f783849feb2c2929e3c96f27aa630ff6aea1af685176762b29b882340244` | `dc92666005f3cbf70c330242ab4f289454e4c1f1cfdb9c5e2603b5d74f539141` |
| `failure/run_results.json` | `0a6009601ad5687669108f66e2fbc14cf83c09b71cc7033beabc2eaccae42ca2` | same |
| `dagster-graph.json` | `c1ee5725d6249672803fce4d582c15041401bffd2280da1d5a7a3f4577998738` | same |

## Contents checked

No absolute path of the host, no credential and no secret value. The error messages in `failure/run_results.json` name the Compose service `polaris:8181` and the principal `mg_writer`, both defined in this repository. `metadata.env` is empty and `send_anonymous_usage_stats` and `user_id` are null.

`success.expected.jsonl` and `failure.expected.jsonl` are the extractor's output for the two runs, written with `MG_WRITE_EXPECTED=1` and reviewed. Rewritten on 2026-12-16, when each node's `runs` relation gained its `timing` phases: the 14 node relations of each run changed, nothing else. Rewritten on 2026-12-30, when `demo/dbt/catalogs.yml` got a placeholder for the port: only that file's SHA-256 changed.
