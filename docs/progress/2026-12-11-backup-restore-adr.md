# 2026-12-11 — Data loss and device compromise: threat model and ADR-0010 (proposed)

- **PR:** [#28](https://github.com/Roan-NB1103/morrow-glow/pull/28) (draft), branch `claude/m1-backup-restore-adr`, from `main` (12aae6e). Independent of #26 and #27.
- **Origin:** founder review of 2026-12-11. A design closed to the network concentrates all data on one device, so an attack on that device by another route loses the data assets at once. The founder asked for the threat-model items and a backup/restore ADR. Not a roadmap deliverable yet; the ADR proposes moving the roadmap's W15 item earlier.

## Acceptance test

1. The threat model has two new items:
   - TM-C8, data loss on a single device;
   - TM-C9, a compromised user device.

   Each states its controls, how they are verified and their state. Both are honest: there is no backup today, and the host file modes are not tested.
2. ADR-0010 (Proposed) records:
   - what would be lost, by kind of data;
   - five rules: definitions in git, backup and restore commands, an off-device copy out of the device's reach, the key apart from the device, a tested restore;
   - host guidance and timing;
   - candidate tools as "to verify" (not chosen without verification, `AGENTS.md` rule 2);
   - a validation plan.
3. `pre-commit run --all-files` passes.

## Evidence

```text
$ pre-commit run --all-files
gitleaks / actionlint / zizmor / dependency inventory / domains / domains-selftest: Passed
```

Facts checked on `main`:

- `compose.yaml` has the volumes `postgres-data` and `rustfs-data`.
- The Compose README says "There is no backup command yet".
- `reset.sh` is a dry run unless `--yes`.
- `init-secrets.sh` uses `umask 077` and `chmod 600`/`700`. `smoke-test.sh` checks the modes of the secret files inside the containers only (0400).

The licences and releases of the candidate tools were not checked: this session's GitHub access covers this repository only. They are listed as "to verify" in the ADR.

## Review pass (later on 2026-12-11)

The agent reviewed this PR again while the founder was away and found a gap in rule 2.

- **The gap.** A restore on another device would come with a new secrets file. The Polaris root secret, however, is fixed in the catalog at the first start, and the bootstrap job needs it on every start (Compose README, "Known limitations"; `lakehouse/bootstrap.sh` gets a root token first). A restored catalog would lock the bootstrap job out.
- **The fix.** Rule 2 now puts the secrets file into the encrypted archive, and the validation plan gains a restore into a new project without a secrets file. This is one more reason for rule 4: the archive then holds credentials.
- **Also updated:** the D007 references, which now reflect the founder's decision of 2026-12-11 (Team mode is a v1.0.0 must). After #29 was merged, the Related line says that ADR-0011 is accepted.

## Waiting on the founder

- Review and accept this PR into `main`.
- Decide ADR-0010, including the timing: M2 instead of W15.
- Decide later, if relevant: any paid off-device target.
