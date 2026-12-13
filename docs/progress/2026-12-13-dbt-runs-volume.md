# W7: dbt's run directories on a volume (ADR-0014, decision 6)

- Date: 2026-12-13
- PR: draft, branch `claude/m2-dbt-runs-volume`, from `main` (independent of #57 and #58)
- Milestone: M2 (approved), roadmap W7, "dbt/dlt metadata extractors": the part of [ADR-0014](../adr/0014-dbt-and-dlt-metadata-extractors.md) that changes the Dagster code location (decision 6, validation item 7). The extractors themselves are #57 (dbt) and #58 (dlt).

## Acceptance test

1. With `DBT_TARGET_PATH` on a volume, a run leaves no dbt directory in the code location's `/tmp`, and `/tmp` grows by less than 1 MB per run (it grew by 5.5 MB before; ADR-0014 validation item 7).
2. Each run's dbt directory, with `manifest.json` and `run_results.json`, is in the `dbt-runs` volume and survives stopping and starting Dagster's containers.
3. Retention keeps the newest 50 run directories: `scripts/dagster.sh launch` prunes before it queues a run, `prune-runs` prunes on demand, and neither touches anything in the volume that is not a run directory (a file, another directory, a symbolic link with a run directory's name, or the link's target).
4. The extractor's input can be taken out: `scripts/dagster.sh export-runs DIR` copies exactly `manifest.json` and `run_results.json` of every run directory, byte for byte, and nothing else; a directory that is not empty is refused.
5. Only the code location mounts the volume, owned by its user with mode 0700; no secret value is in it.
6. The helper follows no symbolic link and never blocks on a FIFO (unit tests).

## Result

RESULT_PENDING

## What changed

- `demo/dagster/compose.dagster.yaml`: a volume `dbt-runs`, mounted at `/var/lib/mg-dbt-runs` in `dagster-code` only; `DBT_TARGET_PATH` set to it in `dagster-code`; `dagster-data-init` gives both volumes to uid 10021 with mode 0700 (one loop instead of one command).
- `demo/dagster/scripts/dbt_runs.py` (new, standard library only), run in the code location by `dagster.sh`: `prune [--keep N] [--dry-run] DIR` and `tar DIR`. A run directory is a directory directly in `DIR` whose name has dagster-dbt's form `<op>-<7 hex>-<7 hex>`; everything else is reported as ignored and left alone. Newest by modification time, by name at the same time. `tar` opens each file with `O_NOFOLLOW` relative to a directory opened with `O_NOFOLLOW`, non-blocking, and keeps only regular files; members get mode 0644.
- `demo/dagster/scripts/dagster.sh`: `export-runs DIR` (through a temporary file, so that a failure of the archive step stops the script; extracted with `--no-same-owner`), `prune-runs [--keep N] [--dry-run]`, and `launch` prunes to the newest 50 first.
- `demo/dagster/tests/test_dbt_runs.py` (new, 10 unit tests) and a pre-commit hook `demo-dagster-tests`.
- `demo/dagster/tests/integration.sh`: the checks under "Result".
- `demo/dagster/README.md`: Usage, Files, How it runs, Security, Tests, Known limitations (the `/tmp` limitation is gone; retention, `prune-runs` and `reset.sh` added).

## Findings

1. **dagster-dbt's directory names match.** The demo's directories are named `mg_retail-<run ID, 7>-<random, 7>` (op `mg_retail`), as in dagster-dbt 0.29.33's `_get_unique_target_path`; `prune-runs --dry-run` counted the run's directory and nothing else.
2. **dbt-oss 2.0.15 writes no `partial_parse.msgpack`**, neither in the start-up parse's `target/` nor in a run directory. dagster-dbt copies that file from `DBT_TARGET_PATH` into each run directory when it exists; with an absolute `DBT_TARGET_PATH` it would look at the volume's top. With dbt-oss there was nothing to copy before this change and there is nothing now, so parsing is unchanged. (With dbt Core 1.x, the documented fallback, the copy would stop working; not tested.)
3. **The start-up parse is not moved.** dagster-dbt's `dbt parse` and `dbt deps` at start-up pass the project's own `target_path` (`dagster_dbt/dbt_project.py`), so the manifest that defines the assets stays in the code location's copy of the project (`/tmp/dagster/dbt/target`), not in the volume.
4. **One run directory takes 5780 KiB** (`du`, this run): compiled SQL, dbt's log, `private/` (dbt-oss's index), `manifest.json`, `run_results.json`, `semantic_manifest.json` and others. 50 take about 280 MiB.

## Deviation from ADR-0014 for the founder to confirm

ADR-0014, decision 6 says "The extractor mounts it read-only" and that older directories are removed "after they are extracted". In this PR:

- The extractor (`morrow-glow extract dbt`, #57) is a command-line program on the host, and a named Docker volume cannot be read from the host without a container. Instead of mounting the volume into a container for the extractor, `scripts/dagster.sh export-runs DIR` copies the two files the extractor reads into a host directory; `extract dbt` then reads that directory.
- Retention counts directories; it does not record what was exported. A user who exports at least every 50 runs loses nothing. A record of extracted runs belongs with the lineage store (next W7 item, "basic execution lineage/provenance").

ADR-0014 is not edited here, so that this PR does not conflict with #58, which appends implementation notes to it. If the founder agrees, the agent adds these two points to the ADR's implementation notes after #58 is merged.

## Waiting on the founder

1. Review and merge this PR (independent of #57 and #58).
2. Confirm the deviation above.
3. Merge #54 too: without it, `reset.sh --yes` leaves the Dagster volumes, now `dbt-runs` as well as `dagster-data`, and exits 1.

## Evidence

RESULT_EVIDENCE
