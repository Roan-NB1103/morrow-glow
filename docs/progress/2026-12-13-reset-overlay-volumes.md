# Fix: `reset.sh` also removes volumes of overlay files (Dagster)

- Date: 2026-12-13
- PR: [#54](https://github.com/Roan-NB1103/morrow-glow/pull/54) (draft), branch `claude/m2-reset-all-volumes`, from `main` (independent)
- Milestone: M2 (approved). A bug in the W2 reset script that the W7 Dagster profile (#48) exposed; found while verifying the Codespaces review environment (#49).

## Problem

`deployments/compose/scripts/reset.sh --yes` ran `docker compose down --volumes --remove-orphans` with `compose.yaml` only. Once the Dagster profile had run, the `dagster-data` volume of `demo/dagster/compose.dagster.yaml` carried the project's label but was not in that file, so `down` left it, and the script's own check reported it and exited 1 ("not removed"). The dry run already listed the volume. `demo/dagster/README.md` named a command that removes it, but that command needs the `MG_DAGSTER_*` and `MG_DBT_*` variables and fails without them.

## Acceptance test

1. With a volume that carries the project's label but is not in `compose.yaml` (as `dagster-data`), the dry run lists it and changes nothing, and `reset.sh --yes` removes it with the rest and exits 0.
2. The old script fails on the same state (the test catches the bug).
3. The rest of the smoke test is unchanged and passes.

## Result

- `reset.sh`: after `down`, it removes the containers, volumes and networks still labelled with the project (each failure is reported by the existing leftover check), then checks that nothing is left. Only this Compose project's label is used, as in the dry run.
- `smoke-test.sh` step 16 creates such a volume before the dry run and expects it listed (3 volumes) and removed.
- `deployments/compose/README.md` and `demo/dagster/README.md` describe the new behavior.

## Evidence

- `deployments/compose/scripts/smoke-test.sh`: 88 `ok`, no `not ok`, exit 0 (2026-12-13), including "reset.sh without --yes exits 0 and lists the volumes, the overlay's too" and "reset.sh --yes removes the project's containers and volumes, the overlay's too".
- Negative control on a copy of `deployments/compose/` with a labelled volume `mg-resetneg_overlay-data` and no stack: the script from `main` exits 1 with "not removed: volume mg-resetneg_overlay-data"; the fixed script exits 0 and the volume is gone.
- `shellcheck` clean.

## Waiting on the founder

- Review and merge. No decision needed.
