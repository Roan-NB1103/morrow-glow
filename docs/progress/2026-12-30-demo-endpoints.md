# 2026-12-30: the demo takes ports and region from config/defaults.env

- PR: (added after opening)
- Summary: the demo's files wrote `rustfs:9000`, `polaris:8181` and `us-east-1` by hand, so a change in `config/defaults.env` (ADR-0022) moved the services but not the demo.
  - `bronze.toml`: `catalog.uri`, `storage.endpoint` and `storage.region` may be left out; `ingest.py` then takes the Playground's. A file that names them keeps working, so `schema_version` stays 2.
  - `profiles.yml.in` and `catalogs.yml`: placeholders, filled in when a container starts by `demo/dbt/scripts/render_config.py`. It replaces the same Python block in two entry scripts.
  - The tests' own connections (`check_bronze.py`, `catalog_gate.py`) follow.
- The service names `rustfs` and `polaris` stay written out, as in `compose.yaml`: they are Compose's names, not shared values.
- After a change of a value the pipeline image must be rebuilt, because it holds a copy of `config/defaults.env`; `morrow-glow up` and `scripts/images.sh` do that.
- Evidence: see the PR.
- Rollback: revert; no stored data changes.
- Waits on the founder: review.
