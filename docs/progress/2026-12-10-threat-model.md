# 2026-12-10 — Threat model v1

- **PR:** [#6](https://github.com/Roan-NB1103/morrow-glow/pull/6) (draft), branch `claude/m0-threat-model`
- **Milestone:** M0, Week 1 deliverable "threat model v1"

## Summary

`docs/security/threat-model.md`: trust zones, assets, adversaries and 41 threats for Phase P and the Playground, each with controls, a verification step with its week, and a status; accepted risks; review triggers; a D007 recommendation that leaves the decision open. Two new agent-identity threats: agent actions appear under the founder's login, so the owner-comment rule needs the `performed_via_github_app` check (TM-A8), and a green PR is technically mergeable by the App while 0 approvals are required (TM-A9).

## Evidence

Check script: all 15 threat classes of `GRAND_DESIGN.md` §4 and all 20 Critical/High design-review findings in sections B–E map to rows; every row complete; links resolve; fails on a removed row. API: PRs #1 and #5 show `performed_via_github_app.slug = claude`. `pre-commit run --all-files`: Passed.

## Waiting on the founder

- Review and accept PR #6.
- Decide on the `AGENTS.md` owner-comment amendment (TM-A8) and the TM-A9 accepted risk.
- D007 before W10.

## Review 2026-12-11

Founder-requested re-review after #7, #10 and #11 were merged:

- **Status corrected:** TM-C1 and TM-C2 are now in place for the Playground (`doctor` end-to-end tests in #11); TM-C2 named an `init` command that does not exist yet and now names `init-secrets.sh`. TM-C4, TM-R5 and TM-G3 point to their draft PRs (#9, #8, #13).
- **Inconsistency fixed:** Z2 said "no published ports except loopback consoles", but the Playground publishes the RustFS S3 API on loopback; aligned with ADR-0001 decision 1 (#5).
- **Threats added from W2 findings:** TM-C7 (secrets in container environment or logs; Polaris prints a generated root secret without bootstrap credentials) and TM-D7 (catalog credential vending). TM-P4 now requires that containers on the stage-2 VM cannot reach the metadata server (Polaris lookup, #9).
- Checks: every table row has its header's cell count; pre-commit passed.
