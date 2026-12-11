# ADR-0005: Project name and namespaces

- Status: Proposed — decision pending with the founder (D001); this record prepares it
- Date: 2026-12-10
- Deciders: founder
- Related: D001 (name, domain / IRI namespace, package and image names, trademark), D011 (repository owner), roadmap W2 "D001 namespace reservation", GRAND_DESIGN.md §3 (CLI name), ADR-0003 (ontology IRIs)

## Context

The working name `morrow-glow` is the repository name. GRAND_DESIGN.md calls final brand, domain and package names open (D001); `AGENTS.md` asks for them to be reserved before the first tag. Some identifiers are cheap to change now and costly later:

- **Published IRIs** (ontology terms, API groups) should never change once data refers to them. The ontology work in W8 and the API in W10 will start publishing them.
- **Image and package names** end up in users' configuration and in signing identities (D008, D011).
- **Binary name.** GRAND_DESIGN warns that a generic name such as `platform` collides on `PATH`.

The founder chooses the name, does the trademark check and makes the reservations: most reservations are public actions under the founder's identity, which agents do not take (`AGENTS.md` rules 10–11). The agent has not queried any registry or search service for candidate names; this record uses only the repository's own content.

## Decision

Pending. The founder fixes:

1. The project name and its spellings: display name, lowercase slug, Rust crate prefix, Python package prefix, environment-variable prefix.
2. The repository owner (D011), because GitHub Container Registry and signing identities follow it.
3. The IRI namespace: a `w3id.org` path or a domain the project owns.
4. Which registries to reserve now, and which only at first publication.

## Where the name is used today

Counted on 2026-12-10 over `main` and the open agent branches, re-checked on 2026-12-11 after #4, #7, #10 and #11 were merged; progress records, which only link the repository, are not counted.

| Identifier | Current value | Where | Rename cost now |
|---|---|---|---|
| Repository and display name | `morrow-glow` | GitHub URL, `README.md`, `NOTICE` (copyright line "The morrow-glow authors"), `GRAND_DESIGN.md`, workspace `Cargo.toml` (`repository`), comment in `.claude/hooks/session-start.sh` (founder-only file) | Low; GitHub redirects a renamed repository |
| CLI binary | `morrow-glow` | `apps/cli` (#4, #11, merged), help text and tests | Low |
| Rust crate | `morrow-glow-cli` | `apps/cli/Cargo.toml` (#4, merged); `Cargo.lock` | Low; not published |
| Compose project | `morrow-glow` | `deployments/compose/compose.yaml` (#7, merged); `doctor` default (#11, merged) | Low; existing users' volumes are named after it |
| Environment variables | `MG_*` (`MG_POSTGRES_PASSWORD`, `MG_RUSTFS_*`, `MG_COMPOSE_SECRETS_DIR`, `MG_SMOKE_*`, …) | Compose scripts and smoke test (#7, #10, merged) | Low now; breaking once users have secrets files |
| API group / IRI placeholder | `semantic.morrow-glow.example/v1alpha1` | `GRAND_DESIGN.md` §3 | None yet; high once published |
| Spike project | `mg-spike` | `spikes/` (PR #12) | None |

## Namespaces to decide and reserve

| Namespace | Form | Depends on | Who | Note |
|---|---|---|---|---|
| GitHub owner | user or organization | D011 | Founder | Also determines `ghcr.io/<owner>/…` and keyless-signing identities (D008) |
| Container images | `ghcr.io/<owner>/<name>-…` and optionally Docker Hub `<namespace>/…` | D011 | Founder | GRAND_DESIGN: v0.1.0 does not redistribute third-party images; only own images |
| IRI namespace | `https://w3id.org/<name>/…` or `https://<domain>/…` | Name | Founder | A `w3id.org` entry is added by a pull request to the public `perma-id/w3id.org` repository; a domain needs renewal for as long as the IRIs live |
| Domain | `<name>.<tld>` | Name | Founder | Optional if `w3id.org` is used for IRIs; still useful for docs and the security contact |
| Rust crates | `<name>-cli`, `<name>-core`, … | Name | Founder, at first publication | crates.io treats `-` and `_` as the same name; its usage policy discourages reserving names without real content |
| Python packages | `<name>-…` | Name | Founder, at first publication | PyPI compares names after PEP 503 normalization (case, `-`, `_`, `.`) |
| npm | `@<scope>/…` | Name | Founder, only if packages are published | The web UI ships inside the product; npm publication is not planned for v0.1.0 |
| Trademark | name in the intended jurisdictions | Name | Founder | For example J-PlatPat (Japan), USPTO, EUIPO, WIPO Global Brand Database |
| Cloudflare Pages project | `<project>.pages.dev` | Name | Founder, at preview stage 1 (W6) | The subdomain is global and public even behind Access (ADR-0004); a later rename means a new project and new preview URLs |

## Proposed order

1. Shortlist names and run the trademark check (founder).
2. Decide D011 (personal account or organization), since image names and signing identities follow it.
3. Fix the slug and prefixes. An agent PR then renames the identifiers in the table above in one change (the comment in `.claude/hooks/session-start.sh` is the founder's to change). Until then, M1 work (approved 2026-12-11) keeps the working name and the same prefixes (`morrow-glow`, `MG_*`), so the rename stays one mechanical change; each week of W3–W4 adds identifiers (Polaris service, catalog bootstrap).
4. Register the IRI namespace (`w3id.org` pull request or domain) before W8 publishes ontology IRIs. Replace the `*.example` placeholder in `GRAND_DESIGN.md`. Set the domains and the IRI namespace in `config/domains.toml` with `meta.status = "final"` and run `python3 tools/domains.py write`; `check` then verifies that no placeholder and no hard-coded copy is left (ADR-0009).
5. Claim registry names at first publication (W14–W16), unless the founder prefers to claim them earlier.

## Validation plan

- The trademark check is recorded in the founder's private decision log (business records stay outside this repository).
- After the rename PR, `git grep -i morrow` finds only historical records. CLI, Compose, `doctor` and smoke tests pass under the new names.
- The IRI namespace resolves (redirect in place) before the first ontology release.

## Replacement path

Until v0.1.0, renaming is a single repository-wide change plus a GitHub repository rename. After the first release, keep the old image and package names as deprecated aliases for one release, and never reuse or redirect published IRIs to different meanings.
