# syntax=docker/dockerfile:1
# The product image, morrow-glow:local (compose.control-plane.yaml): the
# Control Plane and the web UI (ADR-0017), built from source here, so the
# image is the same on Linux and macOS hosts. One image, two services: `control-plane` runs the default
# entry point, `web` runs /usr/local/bin/morrow-glow-web.
# Runtime: distroless cc (glibc, no shell, no package manager), non-root.
# Build context: the repository root (scripts/control-plane.sh).
# cargo draws its progress bar, which `morrow-glow up` reads from the build's
# output.
#
# Behind a TLS-intercepting proxy, pass its CA bundle as the optional build
# secret `ca_bundle` (scripts/control-plane.sh does so when MG_BUILD_CA_BUNDLE
# names a file); it is used by the build steps only and is not in any layer.

# Rust 1.99.0 on Debian trixie, index digest checked 2026-12-24; the same
# toolchain as rust-toolchain.toml, whose file is not copied so that rustup
# downloads nothing.
FROM rust:1.99.0-slim-trixie@sha256:2752b332db73fdbb7dc576f06c82ed1f312005784ef913d7e04a28f5f55dc581 AS rust

FROM rust AS control-plane
ENV CARGO_TERM_PROGRESS_WHEN=never
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY config/defaults.env config/defaults.env
COPY crates crates
COPY connectors connectors
COPY apps/cli apps/cli
RUN --mount=type=secret,id=ca_bundle,required=false \
    --mount=type=cache,target=/usr/local/cargo/registry,id=mg-cp-registry \
    --mount=type=cache,target=/src/target,id=mg-cp-target \
    if [ -f /run/secrets/ca_bundle ]; then export CARGO_HTTP_CAINFO=/run/secrets/ca_bundle; fi; \
    CARGO_TERM_PROGRESS_WHEN=always CARGO_TERM_PROGRESS_WIDTH=100 cargo build --locked --release -p morrow-glow-control-plane \
 && cp target/release/morrow-glow-control-plane /morrow-glow-control-plane

# The web UI's assets: Node 22.23.5 (the version of the development
# environment) on Debian trixie, index digest checked 2026-12-25; packages
# from package-lock.json (npm ci checks each one's integrity hash).
FROM node:22.23.5-trixie-slim@sha256:f0960f8dc047f358e3fb428f36ccba21732194fa5f0cac849f401e63e62fb9e6 AS web-assets
WORKDIR /src/apps/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN --mount=type=secret,id=ca_bundle,required=false \
    --mount=type=cache,target=/root/.npm,id=mg-web-npm \
    if [ -f /run/secrets/ca_bundle ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca_bundle; fi; \
    npm ci --no-audit --no-fund
COPY apps/web/ ./
# Colors, fonts and the sign, shared with the website (ADR-0030).
COPY brand /src/brand
# Read by the Vite plugin that renders the shared defaults (ADR-0022).
COPY config/defaults.env /src/config/defaults.env
RUN npm run build
# For dbt's docs site in the browser (ADR-0031): from extensions.duckdb.org,
# checked against the script's hashes.
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca_bundle; fi; \
    NODE_USE_ENV_PROXY=1 npm run duckdb-extensions

# The web UI's server: its own workspace and lock file (ADR-0017, decision 1).
FROM rust AS web
ENV CARGO_TERM_PROGRESS_WHEN=never
WORKDIR /src/apps/web
COPY apps/web/Cargo.toml apps/web/Cargo.lock ./
# Values shared with the Control Plane (crate morrow-glow-defaults, ADR-0022).
COPY crates/defaults /src/crates/defaults
COPY config/defaults.env /src/config/defaults.env
COPY apps/web/src src
RUN --mount=type=secret,id=ca_bundle,required=false \
    --mount=type=cache,target=/usr/local/cargo/registry,id=mg-web-registry \
    --mount=type=cache,target=/src/apps/web/target,id=mg-web-target \
    if [ -f /run/secrets/ca_bundle ]; then export CARGO_HTTP_CAINFO=/run/secrets/ca_bundle; fi; \
    CARGO_TERM_PROGRESS_WHEN=always CARGO_TERM_PROGRESS_WIDTH=100 cargo build --locked --release --bin morrow-glow-web \
 && cp target/release/morrow-glow-web /morrow-glow-web

# The `morrow-glow` command (apps/cli) as one static binary (musl), which
# runs on any Linux host whatever its glibc; not part of the image below.
# Taken out with `--target cli --output type=local,dest=DIR`
# (.devcontainer/preview.sh does so in a codespace).
FROM rust AS cli-build
ARG TARGETARCH
ENV CARGO_TERM_PROGRESS_WHEN=never
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY config/defaults.env config/defaults.env
COPY crates crates
COPY connectors connectors
COPY apps/cli apps/cli
RUN --mount=type=secret,id=ca_bundle,required=false \
    --mount=type=cache,target=/usr/local/cargo/registry,id=mg-cp-registry \
    --mount=type=cache,target=/src/target,id=mg-cli-target \
    if [ -f /run/secrets/ca_bundle ]; then export CARGO_HTTP_CAINFO=/run/secrets/ca_bundle SSL_CERT_FILE=/run/secrets/ca_bundle; fi; \
    case "$TARGETARCH" in amd64) arch=x86_64 ;; arm64) arch=aarch64 ;; *) echo "unsupported: $TARGETARCH" >&2; exit 1 ;; esac; \
    rustup target add "$arch-unknown-linux-musl" \
 && cargo build --locked --release -p morrow-glow-cli --target "$arch-unknown-linux-musl" \
 && cp "target/$arch-unknown-linux-musl/release/morrow-glow" /morrow-glow

FROM scratch AS cli
COPY --from=cli-build /morrow-glow /morrow-glow

# Debian 13, index digest checked 2026-12-24.
FROM gcr.io/distroless/cc-debian13:nonroot@sha256:147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd
COPY --from=control-plane /morrow-glow-control-plane /usr/local/bin/morrow-glow-control-plane
COPY --from=web /morrow-glow-web /usr/local/bin/morrow-glow-web
# The web UI reads its templates and built assets relative to APP_BASE_PATH.
COPY --from=web-assets /src/apps/web/public /opt/morrow-glow/web/public
COPY --from=web-assets /src/apps/web/resources/views /opt/morrow-glow/web/resources/views
# The demo's catalog map and ontology, which the Control Plane reads
# (compose.control-plane.yaml).
COPY demo/dbt/catalogs.yml /opt/morrow-glow/dbt/catalogs.yml
COPY demo/ontology /opt/morrow-glow/ontology
# From config/defaults.env (ADR-0022), passed by scripts/images.sh; a build
# without them fails instead of running as root.
ARG MG_PRODUCT_UID
ARG MG_PRODUCT_GID
ARG MG_CONTROL_PLANE_CONTAINER_PORT
USER ${MG_PRODUCT_UID:?}:${MG_PRODUCT_GID:?}
EXPOSE ${MG_CONTROL_PLANE_CONTAINER_PORT:?}
ENTRYPOINT ["/usr/local/bin/morrow-glow-control-plane"]
