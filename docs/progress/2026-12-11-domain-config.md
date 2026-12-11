# 2026-12-11 — Domain configuration: one source, generated dependents

- **PR:** [#25](https://github.com/Roan-NB1103/morrow-glow/pull/25) (draft), branch `claude/m1-domain-config`, from `main` (independent of the other open PRs).
- **Origin:** founder request of 2026-12-11 (keep the dev and prod domains in one config, so that a change there reaches every dependent place). Not a roadmap deliverable; done during M1 (approved). Design: ADR-0009 (Proposed).

## Acceptance test

1. `config/domains.toml` is the only place that holds the project's domains and published identifiers.
2. `python3 tools/domains.py write` propagates a changed value to every dependent place: the generated files under `config/generated/` and the managed blocks in `deployments/compose/README.md`.
3. `python3 tools/domains.py check` fails (exit 1) for each of these:
   - a stale generated file or managed block;
   - a hard-coded copy of a managed value in a tracked code or config file;
   - a reserved or empty value with `meta.status = "final"`;
   - a dev domain that is not loopback (D007);
   - an unknown key, or a value with unsafe characters.
4. With the real values and `status = "final"`, the check passes. The check runs in pre-commit, and a CI step is staged.

## Result

`python3 tools/domains.py selftest`: 15/15 ok. `python3 tools/domains.py check` on this branch: 0 problems (4 generated files, 1 managed file and 37 tracked code/config files scanned).

The first `pre-commit run --all-files` failed on this branch itself: `tools/domains.py hard-codes 'morrow-glow.example'`. The tool's docstring used the placeholder in an example. The example now uses `www.example.org`; the tool is not exempt from its own scan.

Scenarios on a working copy. The config, README and generated files were restored afterwards and are identical to the committed state (`diff`).

| # | Change | Result |
|---|---|---|
| 1 | prod `site_domain` changed in the config only | `check` exit 1: `domains.json`, `domains.prod.env` and the README block are out of sync. After `write`, 0 problems; the README shows the new value. |
| 2 | `status = "final"` with the placeholders | Exit 1: `identifiers.iri_base, identifiers.api_group, environments.prod.site_domain` are still placeholders. The preview value `morrow-glow.pages.dev` is not a reserved name; it follows D001 by hand. |
| 3 | `status = "final"` with test values (`https://w3id.org/glow-test/`, `glowtest.dev`, …), dev kept on `localhost` | `write`, then `check`: 0 problems |
| 4 | Scenario 3, plus a tracked `apps/cli/src/zz_probe.rs` containing `"semantic.glowtest.dev/v1alpha1"` (`git add -N`) | Exit 1: `apps/cli/src/zz_probe.rs hard-codes 'semantic.glowtest.dev'` |
| 5 | README managed value edited by hand | Exit 1: the managed block is out of sync |
| 6 | dev `site_domain = "dev.example.net"` | Exit 1: `environments.dev.site_domain must be a loopback name (D007)` |

The README section renders as intended. With `markdown-it-py` 3.0.0 (CommonMark), each list item shows only the formatted value, and the markers are inline HTML comments.

## What changed

| File | Change |
|---|---|
| `config/domains.toml` | The source. It has three tables: `[identifiers]` (`iri_base`, `api_group`: one value for every environment), `[environments.dev/preview/prod]` (`site_domain`) and `[managed]` (the files with managed blocks). Status is `placeholder`. |
| `config/generated/domains.json`, `domains.{dev,preview,prod}.env` | Generated, for code and runtime (`MG_DOMAIN_ENV`, `MG_SITE_DOMAIN`, `MG_IRI_BASE`, `MG_API_GROUP`). |
| `tools/domains.py` | `check`, `write`, `show`, `selftest`. Standard library only, Python 3.11+. |
| `deployments/compose/README.md` | Section "Project domains", with three managed blocks. |
| `docs/adr/0009-domain-configuration.md` | The design (Proposed). |
| `GRAND_DESIGN.md` §3 | One sentence: the values live only in the config (ADR-0009). |
| `docs/adr/0005-project-name-and-namespaces.md` | Step 4 of the proposed order: the D001 switch is a config change with `status = "final"`. |
| `.pre-commit-config.yaml` | Hooks `domains` (always) and `domains-selftest` (when the tool changes). |
| `.github/workflows-pending/ci.yml` | Step "Domain configuration (offline, ADR-0009)" in the hygiene job. The founder moves it. |
| `.github/CODEOWNERS` | `/config/` owned by the founder, because the values are a founder decision (D001). |

## Decisions

- **Identifiers are separate from locations.** The IRI base and the API group are not per environment, because a different value in dev and prod would give the same concept two identities (`GRAND_DESIGN.md` §3).
- **Three environments.** dev, preview (ADR-0004 stage 1, the Pages host) and prod. The preview host is a project-controlled name that follows D001, so it belongs in the same file.
- **No bind address in the config.** Compose keeps a literal `127.0.0.1`, and `doctor` checks it. A bind address taken from a variable could publish a service by mistake.
- **The scan runs at both statuses.** A copy of today's placeholder therefore cannot be hard-coded and survive the D001 switch.
- **Markdown is not scanned.** ADRs and progress records cite values as history, and a doc that must track the current value uses a managed block.

## Limitations and follow-ups

- No code reads the generated files yet. The first consumers are the preview (W6), the ontology (W8) and the API (W10). How a Rust crate reads the values is decided with the first one.
- The scan matches substrings in tracked files only. It does not find a value that is split, encoded or assembled at run time.
- Nothing yet freezes the published identifiers after the first release (follow-up in ADR-0009).
- The prose in `GRAND_DESIGN.md` and the ADRs is updated by the D001 rename PR (ADR-0005), not by the tool.

## Waiting on the founder

- Review and merge this PR (draft). Decide ADR-0009 (Proposed).
- Move `.github/workflows-pending/ci.yml` to `.github/workflows/ci.yml`, together with the moves already pending.
