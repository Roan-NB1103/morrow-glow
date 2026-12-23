# Dev container: uv 0.13.4 (compromised CA root removed)

Date 2026-12-22 (JST). Draft PR from `claude/fix-uv-tls-roots`, from `main`. Finding outside the milestone, in its own PR.

On the push of 2026-12-22 GitHub reported two Dependabot alerts on `main` (one critical, one moderate). The agent cannot read alerts (HTTP 403), so it checked every lockfile itself:

- Python (`pip-audit` 2.9.0, PyPI advisory data, every `requirements*.txt`): **uv 0.11.32** in `.devcontainer/requirements-tools.txt` has GHSA-hq85-5cpj-mr62 (PYSEC-2026-4321): its vendored TLS roots include a root whose intermediate CAs' keys are compromised, so an attacker could present a certificate uv accepts for any host. Fixed here: 0.13.4, the lowest release without it (Dependabot's choice too). **orjson 3.13.0** (Dagster set, via dagster-dbt) has the four advisories already known (PYSEC-2026-4403 to -4406), still without a fixed release; its exposure and acceptance stay as recorded (`demo/dagster/README.md`, `docs/status.md`).
- Rust (`tools/cargo-deny.sh advisories`, RustSec): no advisory, also with the Control Plane crates of #82.

Whether these are the two alerts GitHub counts cannot be confirmed from here; the founder sees them under Security, Dependabot.

Evidence: `.devcontainer/install-tools.sh` installs uv 0.13.4 from the hashes (`uv 0.13.4`); with 0.11.32 and with 0.13.4 the Dagster (108 distributions), ingestion (65) and dbt runtime (4) sets install with exit 0 and byte-identical files (all files hashed, except `RECORD` and `INSTALLER`, which name the installer); `tools/license_watch.py` passes.
