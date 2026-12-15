# W7: dbt's run directories on a volume (ADR-0014, decision 6)

- Date: 2026-12-13
- PR: [#59](https://github.com/Roan-NB1103/morrow-glow/pull/59) (draft), branch `claude/m2-dbt-runs-volume`, from `main` (independent of #57 and #58)
- Milestone: M2 (approved), roadmap W7, "dbt/dlt metadata extractors": the part of [ADR-0014](../adr/0014-dbt-and-dlt-metadata-extractors.md) that changes the Dagster code location (decision 6, validation item 7). The extractors themselves are #57 (dbt) and #58 (dlt).

## Acceptance test

1. With `DBT_TARGET_PATH` on a volume, a run leaves no dbt directory in the code location's `/tmp`, and `/tmp` grows by less than 1 MB per run (it grew by 5.5 MB before; ADR-0014 validation item 7).
2. Each run's dbt directory, with `manifest.json` and `run_results.json`, is in the `dbt-runs` volume and survives stopping and starting Dagster's containers.
3. Retention keeps the newest 50 run directories: `scripts/dagster.sh launch` prunes before it queues a run, `prune-runs` prunes on demand, and neither touches anything in the volume that is not a run directory (a file, another directory, a symbolic link with a run directory's name, or the link's target).
4. The extractor's input can be taken out: `scripts/dagster.sh export-runs DIR` copies exactly `manifest.json` and `run_results.json` of every run directory, byte for byte, and nothing else; a directory that is not empty is refused.
5. Only the code location mounts the volume, owned by its user with mode 0700; no secret value is in it.
6. The helper follows no symbolic link and never blocks on a FIFO (unit tests).

## Result

`demo/dagster/tests/integration.sh`: **170 checks, all passed** (2026-12-13, linux/amd64, Docker Engine 29.9.3, Compose v5.7.1, as root; test project `mg-dagster-32008`). Unit tests: `python3 -m unittest discover -s demo/dagster/tests`, 10 passed; `pre-commit run --all-files` passed.

- **`/tmp`:** after the first run, no dbt directory in the code location's `/tmp`, which grew by 0 KB (5.5 MB a run before).
- **Volume:** the run's directory (`mg_retail-3578b7b-3725669`) is in `dbt-runs` with `manifest.json` and `run_results.json`, and is still there after `scripts/dagster.sh stop` and `up`. The volume belongs to uid 10021 with mode 0700; the webserver and the daemon do not have it.
- **Export:** after all runs of the test (11 run directories, retries included), `export-runs` copied the volume's 20 `manifest.json` and `run_results.json` files, byte for byte (SHA-256), and nothing else. One run directory had neither file. The test does not print run IDs, but only one run did not end normally: the run whose container was killed (step 9). A second export into the same directory was refused (exit 2).
- **Retention:** with 55 older run directories, a file, another directory and a link named like a run directory added, `launch` first removed exactly the 16 oldest run directories, all of them added ones, and its run succeeded. Every real run directory, the other entries and the link's target were still there. `prune-runs --dry-run` then reported the one directory over 50 and removed nothing; `prune-runs` removed it.
- **Secrets:** none in any output, log, the code location's 294 files, the instance's 47 files or the 4492 files of dbt's run directories.

The first run of the extended test (project `mg-dagster-2863`, the same day) had 168 of 170 checks passing. Both failures were in the new checks, not in the code under test:

- the export check expected every run directory to be exported, but the killed run's has neither file;
- the retention check counted with `find -regex` in its default (emacs) syntax, which has no `{7}`.

Both checks are fixed (commit "fix two checks of the dbt-runs integration test").

## What changed

- `demo/dagster/compose.dagster.yaml`: a volume `dbt-runs`, mounted at `/var/lib/mg-dbt-runs` in `dagster-code` only; `DBT_TARGET_PATH` set to it in `dagster-code`; `dagster-data-init` gives both volumes to uid 10021 with mode 0700 (one loop instead of one command).
- `demo/dagster/scripts/dbt_runs.py` (new, standard library only), run in the code location by `dagster.sh`: `prune [--keep N] [--dry-run] DIR` and `tar DIR`. A run directory is a directory directly in `DIR` whose name has dagster-dbt's form `<op>-<7 hex>-<7 hex>`; everything else is reported as ignored and left alone. Newest by modification time, by name at the same time. `tar` opens each file with `O_NOFOLLOW` relative to a directory opened with `O_NOFOLLOW`, non-blocking, and keeps only regular files; members get mode 0644.
- `demo/dagster/scripts/dagster.sh`: `export-runs DIR` (through a temporary file, so that a failure of the archive step stops the script; extracted with `--no-same-owner`), `prune-runs [--keep N] [--dry-run]`, and `launch` prunes to the newest 50 first.
- `demo/dagster/tests/test_dbt_runs.py` (new, 10 unit tests) and a pre-commit hook `demo-dagster-tests`.
- `demo/dagster/tests/integration.sh`: the checks under "Result".
- `demo/dagster/README.md`: Usage, Files, How it runs, Security, Tests, Known limitations (the `/tmp` limitation is gone; retention and `prune-runs` added; the `reset.sh` limitation was removed again when #54 was merged on 2026-12-16).

## Findings

1. **dagster-dbt's directory names match.** The demo's directories are named `mg_retail-<run ID, 7>-<random, 7>` (op `mg_retail`), as in dagster-dbt 0.29.33's `_get_unique_target_path`; `prune-runs --dry-run` counted the run's directory and nothing else.
2. **dbt-oss 2.0.15 writes no `partial_parse.msgpack`**, neither in the start-up parse's `target/` nor in a run directory. dagster-dbt copies that file from `DBT_TARGET_PATH` into each run directory when it exists; with an absolute `DBT_TARGET_PATH` it would look at the volume's top. With dbt-oss there was nothing to copy before this change and there is nothing now, so parsing is unchanged. (With dbt Core 1.x, the documented fallback, the copy would stop working; not tested.)
3. **The start-up parse is not moved.** dagster-dbt's `dbt parse` and `dbt deps` at start-up pass the project's own `target_path` (`dagster_dbt/dbt_project.py`), so the manifest that defines the assets stays in the code location's copy of the project (`/tmp/dagster/dbt/target`), not in the volume.
4. **One run directory takes 5780 KiB** (`du`, this run): compiled SQL, dbt's log, `private/` (dbt-oss's index), `manifest.json`, `run_results.json`, `semantic_manifest.json` and others. 50 take about 280 MiB.

## Deviation from ADR-0014, confirmed by the founder

Confirmed on 2026-12-15 in the agent session. The two points below are now in ADR-0014's implementation notes.

ADR-0014, decision 6 says "The extractor mounts it read-only" and that older directories are removed "after they are extracted". In this PR:

- The extractor (`morrow-glow extract dbt`, #57) is a command-line program on the host, and a named Docker volume cannot be read from the host without a container. Instead of mounting the volume into a container for the extractor, `scripts/dagster.sh export-runs DIR` copies the two files the extractor reads into a host directory; `extract dbt` then reads that directory.
- Retention counts directories; it does not record what was exported. A user who exports at least every 50 runs loses nothing. A record of extracted runs belongs with the lineage store (next W7 item, "basic execution lineage/provenance").

ADR-0014 was not edited at first, so that this PR would not conflict with #58, which appended implementation notes to it. After #58 was merged (2026-12-14) and the founder confirmed the deviation, `main` was brought into this branch and the two points were added to the ADR's implementation notes.

## Waiting on the founder

1. Review and merge this PR (#57 and #58 are merged).
2. ~~Confirm the deviation above.~~ Confirmed on 2026-12-15.
3. ~~Merge #54 too~~ done (merged 2026-12-16); `main` was merged into this branch and `reset.sh --yes` now removes `dbt-runs` and `dagster-data`.

## Evidence

```text
$ sudo demo/dagster/tests/integration.sh
# Dagster test project mg-dagster-32008
ok - Dagster packages installed: every file matches requirements.txt's hashes
ok - dg check defs passes with no network; dagster-dbt's copy of the dbt project has no profiles.yml
ok - Playground stack, then the code location, the daemon and the read-only webserver (scripts/dagster.sh up) start (37 s)
ok - Bronze: all 9 days loaded
ok - the webserver is published on 127.0.0.1:13050 only
ok - the webserver has no secret, no dbt project, no definitions and no dbt run directories; only the code location has the writer's secret
ok - the daemon has no secret, no dbt project, no definitions and no dbt run directories, is on the internal network only and publishes no port
ok - the code location's dbt-runs volume belongs to its user, mode 0700
…
ok - the latest materialization of each of the 14 models is from this run
ok - all 116 asset checks (dbt tests) ran in this run and passed (116)
ok - the run left no dbt directory in the code location's /tmp (0 KB more in /tmp)
ok - the run's dbt directory mg_retail-3578b7b-3725669 is in the dbt-runs volume, with manifest.json and run_results.json
ok - scripts/dagster.sh prune-runs --dry-run counts the run's directory and nothing else
…
ok - no secret value in any output, log, the code location's 294 files outside its profile, the instance's 47 files or the 4492 files of dbt's run directories
ok - after scripts/dagster.sh stop and up, the webserver still shows the first, the failed and the last run, the latest materializations and checks
ok - the first run's dbt directory is still in the dbt-runs volume after stop and up
# run directories with neither manifest.json nor run_results.json: mg_retail-a3b1099-52c72d9
ok - scripts/dagster.sh export-runs copies the 20 manifest.json and run_results.json files of the 11 run directories, byte for byte, and nothing else
ok - scripts/dagster.sh export-runs refuses a directory that is not empty (exit 2)
ok - scripts/dagster.sh launch first keeps the newest 50 run directories: removes the 16 oldest, all of them old
ok - every real run directory, the file, the other directory, the link and the link's target are still there
ok - scripts/dagster.sh prune-runs: --dry-run removes nothing, then the oldest run directory over 50 is removed
# all checks passed
```
