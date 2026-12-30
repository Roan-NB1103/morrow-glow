# 2026-12-30: the demo takes ports and region from config/defaults.env

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/179
- Summary: the demo's files wrote `rustfs:9000`, `polaris:8181` and `us-east-1` by hand, so a change in `config/defaults.env` (ADR-0022) moved the services but not the demo.
  - `bronze.toml`: `catalog.uri`, `storage.endpoint` and `storage.region` may be left out; `ingest.py` then takes the Playground's. A file that names them keeps working, so `schema_version` stays 2.
  - `profiles.yml.in` and `catalogs.yml`: placeholders, filled in when a container starts by `demo/dbt/scripts/render_config.py`. It replaces the same Python block in two entry scripts.
  - The tests' own connections (`check_bronze.py`, `catalog_gate.py`) follow.
- The service names `rustfs` and `polaris` stay written out, as in `compose.yaml`: they are Compose's names, not shared values.
- After a change of a value the pipeline image must be rebuilt, because it holds a copy of `config/defaults.env`; `morrow-glow up` and `scripts/images.sh` do that.
- `catalogs.yml` is now a template with the same name. The Control Plane and `extract dbt` read only name, type and warehouse from it; the SHA-256 they record is the template's. The dbt extractor's golden files were rewritten: that hash changed, nothing else.
- Considered: dbt's own `env_var()` in both files, which also works with dbt-oss 2.0.15. Not taken: the secrets are filled in by template anyway (ADR-0006), and one mechanism is easier to follow than two.
- Evidence: the ingestion, dbt and Dagster tests, once with the shipped values and once with other ports (PostgreSQL, RustFS, Polaris) and region `eu-west-1`, together with #178, which makes the servers listen on those ports. RustFS accepts any region, so the unit tests, not these runs, show that the region arrives.
- Rollback: revert; no stored data changes.
- Waits on the founder: review.
