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
