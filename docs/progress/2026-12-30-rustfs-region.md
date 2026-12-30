# 2026-12-30: the object store's region in one place

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/165
- Summary: `MG_RUSTFS_REGION=us-east-1` in `config/defaults.env` (new kind of key, `REGION`: 1 to 32 lowercase letters, digits and '-') replaces the region written by hand in Compose, the lakehouse bootstrap, the backup, `doctor`, the smoke test and the object store test. RustFS now gets it too (`RUSTFS_REGION`), so the store and its clients outside the demo name the same one. The bootstrap stops when an existing catalog has another region (drift), as it does for the base location.
- Tests: the lists of kinds in the three renderers (`tools/defaults.py`, `crates/defaults/build.rs`, `apps/web/scripts/defaults.ts`) are compared; removing the kind from the web renderer fails the test.
- Measured on RustFS 1.0.7: GetBucketLocation returns an empty LocationConstraint with `RUSTFS_REGION` unset and with `us-east-1`, and `eu-west-1` with that value; a request signed for `ap-northeast-1` is accepted in all three cases. The value shipped changes no answer.
- Follow-up: the demo's files (`demo/ingestion/bronze.toml`, `demo/dbt/profiles.yml.in`, `demo/ingestion/tests/check_bronze.py`, `demo/ingestion/tests/bronze-timestamp.toml`) also write the endpoints `rustfs:9000` and `polaris:8181` by hand; endpoints and region move together in one PR. Until then a change of `MG_RUSTFS_REGION` does not reach them. Done in `2026-12-30-demo-endpoints.md`.
- Rollback: revert; no stored data changes.
- Waits on the founder: review.
