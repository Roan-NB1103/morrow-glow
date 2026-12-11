# Security policy

## Status

This project is an early preview maintained by one person on a best-effort basis. No version is released yet, and nothing here is intended for production use.

## Supported versions

| Version | Supported |
|---|---|
| `main` branch | Best effort |
| Released versions | None yet |

After the first release, only the latest release receives fixes.

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

Report privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability** (GitHub private vulnerability reporting).

Please include:

- the affected file, configuration or component and commit;
- steps to reproduce, with a minimal proof of concept;
- the impact you expect;
- whether the issue is in this project's code or configuration, or in an upstream component.

Reports without reproduction steps, and automated or AI-generated reports that have not been verified by the reporter, may be closed without detailed review.

## What to expect

- There is **no guaranteed response or fix time**. Reports are handled when the maintainer can.
- Disclosure is coordinated: please allow time for a fix before publishing details. If a fix is not possible, the maintainer may document the risk, disable the affected feature, or mark affected releases as unsafe.
- There is no bug bounty.

## Scope

In scope: code, configuration, CI workflows, container and Compose definitions, and documentation in this repository.

Out of scope here — please report to the upstream project instead: vulnerabilities in upstream components such as Apache Polaris, Apache Iceberg, RustFS, DuckDB, dbt, Dagster, dlt, MetricFlow or Open Ontologies. If such an issue affects how this project configures or uses the component, you may also report that configuration impact here.

The local demo is designed to run on `127.0.0.1` only. Exposing it to a network is unsupported; reports that depend on doing so are still welcome if the project's defaults make the exposure easy to cause by mistake.

## What this repository publishes, and what it does not

This repository is public, and so are its design, code and configuration: the architecture, the ADRs, the threat model, the pinned versions and the known limitations of the local demo. That is deliberate. The project's security rests on its controls, not on keeping the design secret. The controls are:

- ports published on `127.0.0.1` only;
- credentials generated per installation and kept out of the repository;
- an internal network without outbound access;
- least-privilege principals.

An attacker can read everything that is public, so the list below covers what would help an attack, not only what is secret.

The following are **never published**. This covers files, issues, pull requests, commit messages, review comments and discussions; CI logs and artifacts, which are public in a public repository; and screenshots, recordings and posts. It applies to the maintainer, to contributors and to AI agents.

1. **Unfixed vulnerabilities**, including through their fix. Report them privately (see "Reporting a vulnerability"); the maintainer tracks them in a private security advisory until they are fixed. The fix is prepared in the advisory's private fork, not in a public branch or pull request: a public fix, or a commit message that describes the flaw, discloses it before users can update.
2. **Unpublished findings in upstream components.** Report them privately to the upstream project. They are published here only once the upstream fix or advisory is public, or once the maintainer decides on disclosure with the upstream project.
3. **Working exploits** for anything that is not fixed. A known limitation is documented with its impact and its mitigation, not with step-by-step instructions.
4. **Details of a running environment**, for example:
   - IP addresses and host names that are not public;
   - cloud, Cloudflare or other account and team identifiers;
   - access-policy rules, and the accounts or email addresses allowed to sign in;
   - tunnel configuration and admin console URLs.

   The public domains in `config/domains.toml` are the exception: they are published by design (see "Names" below).
5. **Credentials, and where they are kept**: paths outside the repository, vault or key names, key IDs. Secret files stay git-ignored. gitleaks checks every commit and the full history in CI.
6. **Open weaknesses of a running shared or public environment** (preview stage 2 or production, when they exist). They are tracked privately until fixed. Limitations of the local demo, which runs on loopback only, may be documented as known limitations under item 3.
7. **Personal or customer data, employer material, and business or commercial decisions.** These are tracked outside this repository.

When unsure whether something falls under this list, keep it private and ask the maintainer.

**Names.** A domain, `w3id.org` path, Cloudflare Pages project, package name or container image name is registered or reserved first, and only then committed as a real value: in `config/domains.toml` (`meta.status = "final"`, ADR-0009), in docs or in install instructions. Otherwise someone else can claim a name the project has announced, and serve look-alike content or packages under it.

If something on this list is published by mistake:

1. Revoke or rotate any exposed credential first. Removing it does not unpublish it:
   - forks, clones and caches may keep a copy of a commit;
   - GitHub keeps the edit history of issues, pull requests and comments.
2. Remove it from the branch, and delete (not edit) the comment or description.
3. Record the incident privately.
