# Dependency and license inventory

[`inventory.toml`](inventory.toml) lists every upstream component this project uses or plans to use, the license recorded for the checked version, and how that license is re-checked (license watch, `GRAND_DESIGN.md` §2). It covers each Core concern of the component matrix, the pinned repository tooling and the demo data. Transitive dependencies are not listed here: Rust crates are checked with `cargo-deny` (the core workspace with `deny.toml`, which lists every crate; the web application `apps/web`, its own workspace, with `apps/web/deny.toml`: licenses, sources and advisories, ADR-0017), npm packages with `tools/npm_lockfile.py` (below), and image contents with the SBOM in W14.

Status of an entry: `pinned` (exact version and digest or hash in this repository), `proposed` (pinned in an open pull request), `candidate` (named by the design, not integrated; the version is the one whose license was checked) or `project` (this repository's own code).

## Checks

```sh
python3 tools/license_watch.py            # offline: fields, Core coverage, pins in both directions
python3 tools/license_watch.py --online   # also the license watch against upstream metadata
```

Offline (no network; also a pre-commit hook):

- every entry has the required fields with allowed values and an SPDX license expression;
- every Core concern of the `GRAND_DESIGN.md` §2 matrix has an entry;
- every image digest in a tracked YAML file, every hashed requirement in `.github/requirements-ci.txt` and the Rust toolchain in `rust-toolchain.toml` is in the inventory;
- a `pinned` entry's pin appears in every file the entry names, and each of those files exists. A `proposed` entry is pinned in an open pull request, so on other branches a named file may be missing or not carry the pin yet: that is a note, and once every named file carries the pin the check warns that the status should become `pinned`;
- every `image:` reference in a tracked YAML file is pinned by digest.

npm packages (`tools/npm_lockfile.py check`, offline; also a pre-commit hook when a web lockfile changes): every package in `apps/web/package-lock.json` comes from `registry.npmjs.org` with a sha512 integrity hash; a package shipped in the web build carries MIT or Apache-2.0, a build or test tool one of a wider list (the script names both lists and why); no install script runs (`ignore-scripts=true` in `apps/web/.npmrc`, and a package with one is listed by name). A new license or install script is a founder decision.

Online (license watch): for each entry the check asks the source named in `watch` for the license of the recorded version and compares it with `license`, or with `upstream_license` when the entry has one: the source's exact words, for a package whose metadata is not an SPDX expression (`license_source` then says how `license` was read). Other words from the source still fail.

| `watch.method` | Source | Notes |
|---|---|---|
| `pypi` | PyPI JSON API: `license_expression`, else `license`, else the license classifier | |
| `crates` | crates.io API | |
| `npm` | npm registry | |
| `oci-label` | Image label after `docker pull` | A digest-pinned image already present is not pulled again |
| `manual` | A page a person re-reads | Warns when the last check is older than 180 days |

A difference at the recorded version fails the check (exit 1). A different license on the upstream's latest release is a warning: it matters at the next upgrade. Exit 2 means some licenses could not be fetched.

## When a dependency is added or upgraded

1. Add or update the entry: version, pin, `pinned_in`, `license` as the upstream states it for that version, `license_checked`, `license_source`.
2. Run both checks. If `--online` reports a license different from the one recorded before the upgrade, **stop**: that is an escalation trigger in `AGENTS.md`. Record the finding in the pull request and wait for the founder.
3. For `manual` entries, re-read the source page and update `license_checked`.

Verified 2026-12-10: both checks pass on this branch; a changed recorded license, a removed entry, a changed pin and an invalid status each fail; an unknown package exits 2.

Re-verified 2026-12-11 after #4, #7, #10 and #11 were merged: both checks pass on this branch with `main` merged in, and the offline check passes on `main` with this branch and the W2 spike (#12) together; an image without a digest and a `pinned` entry naming a missing file each fail.
