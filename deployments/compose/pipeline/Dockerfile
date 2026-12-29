# syntax=docker/dockerfile:1
# Two images from one build, as Dagster's own Docker and Helm deployments
# split them: the system image runs the Dagster daemon and webservers and
# holds no user code; the user-code image adds the code location's
# definitions, dbt, dlt, the generator and DuckDB, and also runs the
# developers' one-shot dbt and ingestion jobs. Each Compose service starts
# its own command.
#   --target dagster   morrow-glow-dagster:local
#   (default)          morrow-glow-pipeline:local
# Every Python package is checked against the hashes of the requirements files
# and the DuckDB library and extensions against their recorded checksums, by
# the same install scripts that developers run; nothing is downloaded when a
# container runs. Build context: the repository root.
#
# Behind a TLS-intercepting proxy, pass its CA bundle as the optional build
# secret `ca_bundle`; the build steps use it, no layer keeps it.

# Ubuntu 24.04, index digest checked 2026-12-24 (as control-plane/Dockerfile):
# curl, gzip and pip for the install scripts. pip installs for Python 3.13 with
# --python-version and --platform, wheels only, so this stage's own Python
# (3.12) runs nothing that it installs.
FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS packages
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl gzip python3 python3-pip tar \
 && rm -rf /var/lib/apt/lists/*
ENV PIP_BREAK_SYSTEM_PACKAGES=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
COPY demo/dagster/requirements.txt /src/demo/dagster/requirements.txt
COPY demo/dagster/scripts/install-packages.sh /src/demo/dagster/scripts/install-packages.sh
COPY demo/ingestion/requirements.txt /src/demo/ingestion/requirements.txt
COPY demo/ingestion/scripts/install-packages.sh /src/demo/ingestion/scripts/install-packages.sh
COPY demo/dbt/runtime /src/demo/dbt/runtime
COPY demo/dbt/scripts/install-runtime.sh /src/demo/dbt/scripts/install-runtime.sh
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export PIP_CERT=/run/secrets/ca_bundle CURL_CA_BUNDLE=/run/secrets/ca_bundle; fi; \
    /src/demo/dagster/scripts/install-packages.sh /out/site \
 && /src/demo/ingestion/scripts/install-packages.sh /out/ingest-site \
 && /src/demo/dbt/scripts/install-runtime.sh /out/dbt-runtime

# Python 3.13.18 on Debian, index digest checked 2026-12-11 (as the services
# that used it with mounted packages).
# The system image: Dagster's packages, the workspace (where the code
# location listens) and the instance settings; no definitions, no dbt project.
FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS dagster
COPY --from=packages /out/site /opt/morrow-glow/site
COPY demo/dagster/workspace.yaml /opt/morrow-glow/dagster/workspace.yaml
COPY demo/dagster/instance /opt/morrow-glow/dagster/instance
COPY demo/dagster/scripts/with-db-password.sh /opt/morrow-glow/dagster/scripts/with-db-password.sh
ENV PYTHONDONTWRITEBYTECODE=1

# The user-code image: the system image's layers, then the code.
FROM dagster AS pipeline
COPY --from=packages /out/ingest-site /opt/morrow-glow/ingest-site
COPY --from=packages /out/dbt-runtime/duckdb /opt/morrow-glow/duckdb
COPY --from=packages /out/dbt-runtime/extensions /opt/morrow-glow/duckdb-extensions
COPY demo/dbt/runtime/adbc /etc/adbc/drivers
COPY demo/dagster /opt/morrow-glow/dagster
COPY demo/dbt /opt/morrow-glow/dbt
COPY demo/ingestion /opt/morrow-glow/ingestion
COPY demo/generator /opt/morrow-glow/generator
# Shared values that ingest.py and dbt_runs.py read (ADR-0022 decision 3).
COPY config/defaults.env /opt/morrow-glow/config/defaults.env
# No default user and no default command: each Compose service sets its own
# (demo/dagster/compose.dagster.yaml and the files beside it).
