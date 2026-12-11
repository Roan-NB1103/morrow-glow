# 2026-12-10 — Telemetry-off inventory

- **PR:** [#9](https://github.com/Roan-NB1103/morrow-glow/pull/9) (draft), branch `claude/m0-telemetry-inventory`
- **Milestone:** M0, roadmap W2 deliverable "telemetry-off inventory per component"

## Summary

`docs/security/telemetry-inventory.md` records, per Core component, the default outbound behavior, the switch per examined version, the evidence and the status. `tools/observe-egress.sh` measures a container's DNS questions and outbound attempts from start-up; `tools/observe-egress-controls.sh` is its self-test. ADR-0002's telemetry row now holds the measured result.

## Evidence

- Self-test: 7/7 ok, exit 0, about 26 s. Mutants without DNS decoding or SYN detection fail it (exit 1).
- RustFS 1.0.7 at defaults: `version.rustfs.com.` queried; with `RUSTFS_CHECK_UPDATE=false`: nothing (90 s idle; 60 s with S3 put/get).
- PostgreSQL 18.7-alpine: nothing in 90 s.
- Polaris 1.9.1 at defaults: `metadata.google.internal.` queried (also with `NO_GCE_CHECK=true`).
- gitleaks v8.30.1 and actionlint 1.7.12: nothing.
- pre-commit (gitleaks, actionlint, zizmor): Passed.

## Findings

F1 RustFS update check (fixed in PR #7). F2 Polaris GCP metadata lookup, F3 Polaris root secret in stdout, F4 Polaris in-memory persistence: open for W3. F5 Dagster browser-side telemetry: open for W7.

## Waiting on the founder

- Review the inventory's "Rules" section (process proposal).
- F2 and preview stage 2 (ADR-0004): no or a minimal VM service account and metadata blocked from containers, to be decided with the stage-2 spending approval.

## Review 2026-12-11

Founder-requested re-review after #7, #10 and #11 were merged:

- **False-negative risks in the observer fixed:** the target started after a fixed 2 s wait, whether or not `tcpdump` was capturing (start-up lookups could be missed and reported as "none"); DNS questions were reported only for six query types (an MX or SVCB lookup was missed); a target that crashed at start reported exit 0 "nothing observed"; a Docker setup error could exit 1, the code for "something observed". Now: the target starts once `tcpdump` reports it is listening; any query type is reported; a crashed or unstartable target exits 2.
- **Self-test extended** from 7 to 10 checks (MX query, failing target, missing image); two mutants (A/AAAA-only parsing, no incomplete-observation check) each fail the self-test.
- **Re-measured** with the hardened observer, 90 s each: RustFS with the switch none (exit 0), RustFS at defaults `version.rustfs.com.` (exit 1), PostgreSQL none (exit 0), Polaris `metadata.google.internal.` (exit 1): unchanged.
- Status cells updated for the merged #7 and #11 (`doctor` checks the RustFS switch); F3 links threat TM-C7 and the spike's log check.
- Signal handling: INT and TERM now exit after cleanup instead of resuming the script (observer and self-test).
- ShellCheck 0.11.0 clean.

## Update 2026-12-11: Polaris findings from W3

- **F2 source found:** the OpenTelemetry SDK autoconfiguration in Polaris 1.9.1 runs resource providers even with `quarkus.otel.sdk.disabled=true`, and the GCP resource provider looks up `metadata.google.internal`. Thread dumps taken while DNS queries were held unanswered show `GCPPlatformDetector.isRunningOnGcp` under `GCPResourceProvider` and `AutoConfiguredOpenTelemetrySdkBuilder.build`.
- **Switch:** `OTEL_JAVA_DISABLED_RESOURCE_PROVIDERS=io.opentelemetry.contrib.gcp.resource.GCPResourceProvider`. Measured with the observer, 90 s: with this switch and the Playground's other Polaris settings, no DNS query or connection (exit 0); at defaults, `metadata.google.internal.` was queried (exit 1).
- **Applied** in the Playground by draft PR #16, which also resolves F3 (bootstrap with a supplied secret, logs checked) and F4 (persistence in PostgreSQL). The rows now say "Fixed in draft PR #16"; once #16 is merged, they should read as done.
