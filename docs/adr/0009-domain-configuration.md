# ADR-0009: Domain configuration — one source, generated dependents

- Status: Accepted — by the founder in the agent session on 2026-12-11, on three points: published identifiers have one value for every environment; preview is the third environment; bind addresses stay out of the config. Recorded on `main` by #24. Amended on 2026-12-30: nothing generated is committed (see "Amendments")
- Date: 2026-12-11
- Deciders: founder
- Related: founder request of 2026-12-11; D001 (name, domain / IRI namespace), D011 (repository owner), D007 (loopback demo auth); ADR-0004 (preview environment), ADR-0005 (names and namespaces); `GRAND_DESIGN.md` §3 ("Published identifiers are permanent")

## Context

The founder asked on 2026-12-11 for one configuration file that holds the domains of the development and production environments. Changing a domain there must update every place that depends on it, so that the domains are easy to change and to manage.

The domains are placeholders today: the project name is D001 and the repository owner D011, both open. The values already appear, or will appear, in several places:

- the IRI and `apiVersion` example in `GRAND_DESIGN.md` §3;
- ontology IRIs from W8 and API groups from W10;
- the Cloudflare Pages preview host from W6 (ADR-0004);
- the public site and its security contact.

Without a single source, the switch to real names after D001 is a repository-wide search and replace. A copy that the search misses stays wrong, and a wrong published IRI cannot be corrected later.

The values are of two kinds:

- **Published identifiers** (ontology IRI base, API group) name things. They must be the same in every environment; otherwise the same concept has a different identity in dev and in prod.
- **Locations** (where an environment is reached) differ per environment.

Constraints:

- D007: the local stack is reached on loopback only.
- The check runs offline in pre-commit and CI, with no new dependency (Python standard library, like `tools/license_watch.py`).
- Values are written into `.env` files and docs, so a value must not be able to inject a second line.

## Decision

`config/domains.toml` is the only place that holds the project's own domains and published identifiers. `python3 tools/domains.py write` propagates the values to every dependent place. `python3 tools/domains.py check` runs in pre-commit and CI and refuses a stale or hard-coded copy.

### What the config holds

| Table | Keys | Rule |
|---|---|---|
| `[identifiers]` | `iri_base`, `api_group` | One value for every environment |
| `[environments.dev]` | `site_domain` | Must be a loopback name (`localhost`, `127.0.0.1`, `::1`), D007 |
| `[environments.preview]` | `site_domain` | The Pages project host (ADR-0004 stage 1); never loopback |
| `[environments.prod]` | `site_domain` | The public site; never loopback |
| `[meta]` | `status`, `environments` | `placeholder` or `final`; the list of environments |
| `[managed]` | `files` | Text files that contain managed blocks |

The following are **not** in the config:

- **Upstream hosts** (`github.com`, `crates.io`, `pypi.org`, `docker.io`, `extensions.duckdb.org`, …). They are the same in every environment and are pinned where they are used.
- **The repository URL.** It follows D011 and the rename checklist in ADR-0005.
- **Bind addresses.** `compose.yaml` keeps a literal `127.0.0.1`, and `morrow-glow doctor` checks it. A bind address taken from a variable would let a wrong value publish a service on every interface.

### How the values reach their dependents

| Dependent | Mechanism | State |
|---|---|---|
| Code and runtime (Rust, Python, TypeScript, Compose, CI) | Read `config/generated/domains.json` or `config/generated/domains.<env>.env` (`MG_DOMAIN_ENV`, `MG_SITE_DOMAIN`, `MG_IRI_BASE`, `MG_API_GROUP`). The tool writes these files; nobody edits them. | The files are generated and checked now. No code needs a value yet. The first consumers are planned with the preview (W6), the ontology (W8) and the API (W10); how a Rust crate reads the values is decided with the first one. |
| Docs and formats without an include mechanism (Markdown, Turtle, …) | A managed block. `write` replaces the line between a `domains:begin` and a `domains:end` marker with the value, indented like the begin marker, optionally through a one-line `fmt` template (`{}` stands for the value). An identifier block has no `env=`. | In use: `deployments/compose/README.md` ("Project domains"). |
| Design history (ADRs, progress records) | Not rewritten: they record what was true when they were written. | — |

Example of a managed block in Markdown:

```text
- Production site:
  <!-- domains:begin env=prod key=site_domain fmt="`{}`" -->
  `morrow-glow.example`
  <!-- domains:end -->
```

The same in a Turtle file:

```text
# domains:begin key=iri_base fmt='@prefix mg: <{}/ns#> .'
@prefix mg: <https://morrow-glow.example/ns#> .
# domains:end
```

### What `check` enforces

1. **Schema.** The config has exactly the known tables and keys; an unknown key (a typo) is refused. Every listed environment is defined, and every defined environment is listed.
2. **Values.** Only the characters `A-Z a-z 0-9 . : / _ -` are allowed, so no value can inject a line into a `.env` file. dev must be loopback; preview and prod must not be.
3. **Sync.** The generated files and every managed block match the config.
4. **No hard-coded copies.** Tracked code and config files must not contain an identifier or a non-dev `site_domain` outside a managed block. The scan covers files with these suffixes: `.rs .py .ts .tsx .js .mjs .json .toml .yaml .yml .sh .sql .html .env .ttl .rdf .owl .jsonld .nt .nq`, plus `Dockerfile`, `Containerfile`, `Makefile` and `justfile`. The scan runs at both statuses. A copy of today's placeholder therefore cannot be hard-coded now and survive the switch to real names.
5. **Final status.** With `meta.status = "final"`, no identifier and no preview or prod `site_domain` may be a reserved name. Reserved names are `*.example`, `*.test`, `*.invalid`, `*.localhost` and `example.com`/`.net`/`.org` (RFC 2606, RFC 6761), plus empty or loopback values.

Where it runs:

- **pre-commit:** the hook `domains` runs `check` on every commit. The hook `domains-selftest` runs `selftest` when the tool changes.
- **CI:** the step "Domain configuration (offline, ADR-0009)" in the hygiene job of `.github/workflows/ci.yml`.

### Changing a value

1. Edit `config/domains.toml`.
2. Run `python3 tools/domains.py write`.
3. Commit. The pre-commit check confirms that nothing is stale.

For D001, set the real values and `status = "final"` in one change. `check` then proves that no reserved name is left in the config. The scan proves that no code or config file holds the old or the new value outside a managed block. The prose in `GRAND_DESIGN.md` and the ADRs is updated by the rename PR described in ADR-0005.

## Upstream verification

No new dependency and no external service.

| Item | Value | Evidence (command, URL, date) |
|---|---|---|
| Version / image digest | Python standard library (`tomllib`, Python 3.11+); CI runner `ubuntu-24.04` ships Python 3.12 | `tools/domains.py`; https://docs.python.org/3/library/tomllib.html (2026-12-11) |
| License (SPDX) | Project code, Apache-2.0 | `Cargo.toml` workspace license |
| Telemetry / phone-home defaults | None; the tool reads only local files and runs `git ls-files` | Source review |
| Default credentials / bindings | None; the config holds no secret, and the bind address is out of scope (see above) | `config/domains.toml` |
| Security notices | Not applicable | — |
| Reserved names | `.example`, `.test`, `.invalid`, `.localhost`, `example.com/.net/.org` | RFC 2606, RFC 6761 |
| Markdown rendering of a managed block | Inside a list item, the comments are inline HTML and only the formatted value is shown | `markdown-it-py` 3.0.0 (CommonMark) render of `deployments/compose/README.md`, 2026-12-11 |

## Consequences

Positive:

- A domain changes in one place. Stale generated files, managed blocks and hard-coded copies fail before commit and in CI.
- The D001 switch becomes a config change and a status flip, and the check verifies that it is complete.
- Published identifiers cannot diverge between environments, because the config has only one value for them.
- Typos in keys and unsafe characters in values are refused.

Limitations:

- **Markdown is not scanned.** ADRs and progress records cite values as history. A doc that must show the current value uses a managed block.
- **A managed block replaces one line.** A `fmt` template covers the common case of a value inside a line.
- **The scan matches substrings.** It does not find a value that is split, encoded or assembled at run time. An unrelated string that happens to contain a managed value is reported; it then has to use a managed block or a generated file.
- **Only tracked files are scanned.** Files not yet added to git are not checked.
- **Adding a key takes a one-line change to the tool** (`ID_KEYS` or `ENV_KEYS`) and a review. This is intended: the schema stays explicit.
- **Nothing stops a published identifier from changing after the first release.** `GRAND_DESIGN.md` forbids it. A follow-up can freeze the identifiers, for example by recording the published value and refusing a change.

## Amendments

### 2026-12-30: nothing generated is committed (ADR-0022 decision 3)

This record had the tool write `config/generated/domains.json` and one `.env` file per environment, and committed them. ADR-0022, accepted later, decides the opposite for shared values: code reads the source file when it is built or run, and nothing generated is committed. The founder decided on 2026-12-30 that ADR-0022 is right where the two differ.

- `config/generated/` is removed. No code read it (checked on `main` at `5296fde`).
- Code that needs a domain or an identifier reads `config/domains.toml` itself, in the way ADR-0022 decision 3 describes for its language. Compose and shell cannot read TOML; the first such consumer decides how the value is rendered at build or start time, without committing the result.
- Everything else stands: `config/domains.toml` as the one source, the rules for its values, the scan for hard-coded copies, and managed blocks. A managed block is a line in a hand-written document, which has no other way to take a value; `check` keeps it equal to the source.
- Where the sections above name the generated files, this amendment applies.

## Validation plan

State on acceptance (2026-12-11): the first three items passed (#25); the CI step waits on the founder moving `ci.yml`. These checks must keep passing for the ADR to stay Accepted:

- `python3 tools/domains.py selftest` passes (14 checks since the amendment of 2026-12-30).
- The scenarios in `docs/progress/2026-12-11-domain-config.md` behave as recorded:
  - a config-only change is caught, and `write` propagates it;
  - final status with placeholders is refused, and final status with real values passes;
  - a hard-coded copy in a tracked Rust file is caught;
  - a hand-edited managed block is caught;
  - a non-loopback dev domain is refused.
- The pre-commit hooks `domains` and `domains-selftest` pass, and the CI step passes once the founder has moved `ci.yml`.

## Replacement path

The source is plain TOML, and the outputs are plain JSON and `.env` files. Any build-system step or templating tool can replace `tools/domains.py` while reading the same file. The managed-block markers are comments and can be removed without changing the rendered documents.
