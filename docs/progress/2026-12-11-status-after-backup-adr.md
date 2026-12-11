# Status after #26–#29, ADR-0010 direction approved

- Date: 2026-12-11
- PR: draft PR to `main` from `claude/m1-status-after-backup-adr` (status update only; documentation, no code)

## Summary

The founder merged #26 (status after W4), #27 (`SECURITY.md` publication boundary) and #28 (ADR-0010, backup and restore). Asked in the agent session what approving #28 covers, the founder answered: the five rules of ADR-0010 and the move of the work from W15 to M2 are approved. ADR-0010 itself says that it becomes Accepted only when its validation plan passes, so its status now reads "Proposed; direction and timing approved".

Changes:

- `docs/adr/0010-backup-and-restore.md`: status, the five rules marked as approved, timing recorded as a founder decision.
- `ROADMAP_16_WEEKS.md`:
  - W7 gets "backup and restore of the Playground state with a CI restore test (ADR-0010)". The founder approved M2, not a week. W7 was chosen because nothing earlier in M2 depends on it; the founder can move it.
  - W15 keeps a re-test with registry IDs and user data.
- `docs/security/threat-model.md`: TM-C8 and TM-C9 status columns point to the approved design and to Team mode (ADR-0011).
- `docs/adr/0011-authentication-delegation.md`: references to TM-C8, TM-C9 and ADR-0010 "in #28" now point to the threat model and ADR-0010, which are on `main`.
- `docs/adr/0008-polaris-collector.md`: two references still called ADR-0007 "proposed in #20"; it was accepted with #20. Only the references change; ADR-0008 itself stays Proposed.
- `deployments/compose/README.md`: the known limitation "no backup command yet" says that backup is planned for M2.
- `docs/status.md`:
  - the review list for #27 and #28 is gone, and ADR-0010's direction is ticked;
  - the M1 row lists #27 and #28, and the M2 item says that M2 now holds backup and restore;
  - the three merged branches join the branches to delete;
  - a new item records the Dependabot alert with a recommendation.

## Dependabot alert

On the push of 2026-12-11, GitHub reported one moderate Dependabot alert on the default branch. The agent cannot read alerts (HTTP 403), so the cause is not confirmed. The only third-party lockfile that #29 added is `spikes/w10-oidc-mock/Cargo.lock`. It holds `rsa` 0.9.10 through `openidconnect` 4.1.0, which ADR-0011 already lists (RUSTSEC-2023-0071). The spike signs test tokens with keys it generates for each test, and a relying party only verifies signatures. The recommendation in `docs/status.md` is to keep the alert open until W10. Dismissing it is the founder's call.

## Evidence

See the PR description for the commands and results.

## Waiting on the founder

The list in `docs/status.md`. The first item is this PR.
