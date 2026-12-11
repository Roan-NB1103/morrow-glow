# W5: deterministic synthetic retail data generator

- Date: 2026-12-11
- PR: [#34](https://github.com/Roan-NB1103/morrow-glow/pull/34)
- Milestone: M2 (approved), roadmap W5, second deliverable

## Acceptance test

1. The same configuration gives byte-identical files on Python 3.11 to 3.14 (golden checksums), and another seed gives other data.
2. Generating day by day gives the same files as one run, and a re-run writes nothing. A run with another configuration into the same directory stops before writing anything.
3. Every output directory and manifest is labeled synthetic and carries the data license. E-mail addresses use `example.com`.
4. The batches contain the cases the pipeline must handle, and each manifest's ground truth matches a count made independently from the files:
   - updates;
   - one SCD Type 2 change, with orders before and after it;
   - one price change;
   - late-arriving orders;
   - exact duplicates;
   - cancellations and returns.
5. Amounts are consistent: line amounts, order totals and payments. Every reference points to a row of the same or an earlier batch.
6. The configuration is validated strictly. The committed JSON Schema matches the validator.

## Result

All six hold. The 37 unit tests in `demo/generator/tests/` pass locally on:

- Python 3.11.15, 3.12.13, 3.13.18 and 3.14.6;
- the pinned `python:3.14-slim` image (Python 3.14.11), without network, as an unprivileged user.

The pinned `python:3.11-slim` image could not be pulled locally: Docker Hub answered 429 (rate limit). The staged workflow runs both images.

## What is in the PR

- `demo/generator/generate.py`: the generator. It uses only the standard library and has its own SplitMix64 random number generator. Its commands are `generate`, `verify`, `check-config` and `schema`.
- `demo/generator/generator.toml` and `generator.schema.json`: the demo configuration and its JSON Schema.
- `demo/generator/tests/`: the unit tests, a small configuration that makes every case occur, and its golden checksums.
- `demo/generator/README.md`, `DATA-LICENSE.md` and `demo/README.md`: usage, data model, cases, determinism, limitations, and the layout of ADR-0012 with the planned parts marked as planned.
- `demo/ruff.toml`: lint settings for the demo's Python code.
- `.pre-commit-config.yaml`: the unit tests run on commits that change `demo/generator/`.
- `.github/workflows-pending/demo.yml`: a CI workflow, staged for the founder to move into `.github/workflows/`.
- `README.md` and `docs/dependencies/inventory.toml`: the new state and the candidate data license.

## Waiting on the founder

- **D005:** confirm CC0-1.0 as the license of the generated data, or choose another.
- Move `.github/workflows-pending/demo.yml` to `.github/workflows/demo.yml` in this PR.
