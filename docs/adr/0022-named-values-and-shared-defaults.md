# ADR-0022: Named values and shared defaults

- Status: Accepted (2026-12-27). The founder approved `config/defaults.env` and the three layers below in the agent session on 2026-12-27
- Date: 2026-12-27
- Deciders: founder
- Related: `AGENTS.md` section 5 (no magic numbers), ADR-0009 (one domain config, rendered by `tools/domains.py`), ROADMAP 2026-12-27 re-plan (refactor R0)

## Context

`AGENTS.md` asks for no magic numbers: a value that is not self-evident is a named constant with its unit, values shared by several languages live in one defaults file, and a comment says why the value was chosen. The code written before that rule does not follow it. Measured on `main` at 2026-12-27 with `tools/magic_numbers.py`: 751 bare numbers outside tests, fixtures and docs. 26 values recur in two or more languages (233 occurrences); about ten of them are configuration (published and internal ports, container user ids), the rest unit conversions such as 1000 milliseconds per second (classification estimated by reading).

The founder asked that reading code that uses a shared value should not need a second file open to learn what the value means and why.

Established practice keeps the description of a setting in one place and derives what editors show from it: Spring Boot's configuration metadata (`additional-spring-configuration-metadata.json`, shown on hover in IDEs), Helm's commented `values.yaml` with generated value tables, Kubernetes API types whose doc comments become the reference. Linters for bare numbers do not look inside strings, which hold no numeric literals; ruff `PLR2004` ignores 0, 1 and -1 by default, and ESLint `no-magic-numbers` offers `ignore` and `ignoreArrayIndexes` for 0, 1 and array indexes. This check takes those options.

## Decision

1. **Names carry meaning and unit**, in every language: `MG_UP_HEALTH_TIMEOUT_SECONDS`, not `300`. The unit is the last word of the name (`_SECONDS`, `_BYTES`, `_PORT`, `_PER_MILLE`).
2. **Shared values live once in `config/defaults.env`**, `KEY=VALUE` lines with a comment above each value that says what it is and where it comes from (a measurement with its date, an upstream default, an ADR). Compose reads it as an interpolation file (`--env-file config/defaults.env` before the secrets env file, so a later file can override a value), shell scripts with `.`, and image builds as build arguments (`scripts/images.sh` passes every value with `--build-arg`; a Dockerfile declares with `ARG` the ones it uses); it holds no secrets and no environment-specific values (those stay in `config/domains.toml` and the generated secret files).
3. **Editing a value is all it takes.** The builds render the file, as protobuf and OpenAPI code generation do; nothing generated is committed. Rust: `crates/defaults/build.rs` renders constants into the crate `morrow-glow-defaults` on every `cargo build` (Cargo reruns it when the file changes). TypeScript: a Vite plugin renders `resources/js/generated/defaults.ts` when the dev server or a build starts and whenever the file is saved; `tools/web-check.sh` renders it before the type check. Each constant carries the file's description and source as its doc comment, so an editor shows value, unit and reason on hover. Python: the pipeline's Python runs in Compose containers and gets the values as environment variables; there is no Python module. `tools/defaults.py check` checks the file's rules in pre-commit. (Revised 2026-12-27 at the founder's request: an earlier draft of step b committed the generated modules and failed pre-commit until a `write` command was run, which made a one-value change a three-step one.)
4. **Compose and Dockerfiles require the value** with `${MG_NAME:?}`: a command that forgets `--env-file config/defaults.env`, or a build without its arguments, stops with the variable's name instead of starting with an empty port or as root. A port has two names: `MG_<SERVICE>_CONTAINER_PORT` in `config/defaults.env`, where the service listens inside its container, and the published host port (`MG_WEB_PORT`, for developers `MG_RUSTFS_S3_PORT`, `MG_CONTROL_PLANE_PORT`, `MG_DAGSTER_PORT`), set when starting and defaulting to the container port, so that changing it moves only the host side. Every entry point passes the file: `scripts/compose.sh` (and the demo scripts through it), `scripts/reset.sh`, `backup/lib.sh`, `tests/control-plane.sh` and `morrow-glow` (`apps/cli/src/stack.rs`).
5. **Code comments say only why this call uses the value**; they do not repeat the value or the description in `config/defaults.env`.
6. **Local values** used in one language and one place become a named constant next to their use, with the same comment rule.
7. **Exceptions** are listed in `tools/magic_numbers_allow.toml` with a reason: the definition of a published algorithm or format (SHA-256, UUID, calendar arithmetic), and files agents do not edit. 0 and 1, comments, string contents and array indexes in code, HTTP status codes, shell file descriptors, exit statuses and file modes are not reported.
8. **Order of work**, one PR each: (a) this record, the inventory tool and its allow list; (b) `config/defaults.env`, the build-time renderers and the rule check; (c) Compose and shell, Rust, Python, the web UI, each keeping its existing tests unchanged as the proof that behaviour is the same; (d) `tools/magic_numbers.py check` in pre-commit, so new bare numbers fail.

## Consequences

- Reading code: the name says what and in which unit; hovering says why. No second file is needed for either.
- Cost: two small renderers (Rust build script, TypeScript plugin) and a rule check; the units list is kept equal in `tools/defaults.py` and `build.rs`, and a unit test compares them. Images that build Rust or the web assets copy `config/defaults.env` into the build.
- Before the first build or dev-server start, the TypeScript module does not exist yet, so an editor reports it missing until one of them runs.
- `tools/magic_numbers.py` is a heuristic: it can miss a number and report one that needs no name. The allow list and the review catch the rest; the tool reports, the reviewer decides.
- Until step (d), the check reports and does not fail.
- Step (c), Compose and shell (2026-12-27): the resolved `docker compose config` of the product's files, the base developer files and all developer files is byte-for-byte the same before and after (2,267 lines, measured); changing `MG_WEB_CONTAINER_PORT` in the file changed the published port, the container port, `SERVER_PORT` and `APP_URL` together. A `secrets/compose.env` written before this change works unchanged: it never held these values.
