# syntax=docker/dockerfile:1
# The Control Plane image for the Playground (compose.control-plane.yaml):
# the Control Plane and the pinned Open Ontologies (ADR-0003), both built
# from source here, so the image is the same on Linux and macOS hosts.
# Runtime: distroless cc (glibc, no shell, no package manager), non-root.
# Build context: the repository root (scripts/control-plane.sh).
#
# Behind a TLS-intercepting proxy, pass its CA bundle as the optional build
# secret `ca_bundle` (scripts/control-plane.sh does so when MG_BUILD_CA_BUNDLE
# names a file); it is used by the build steps only and is not in any layer.

# Rust 1.99.0 on Debian trixie, index digest checked 2026-12-24; the same
# toolchain as rust-toolchain.toml, whose file is not copied so that rustup
# downloads nothing.
FROM rust:1.99.0-slim-trixie@sha256:2752b332db73fdbb7dc576f06c82ed1f312005784ef913d7e04a28f5f55dc581 AS rust

# Open Ontologies needs git, libclang (bindgen) and OpenSSL to build. Ubuntu 24.04,
# index digest checked 2026-12-24, with the toolchain of the stage above;
# its glibc (2.39) is older than the runtime's (2.41).
FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS open-ontologies
ENV RUSTUP_HOME=/usr/local/rustup CARGO_HOME=/usr/local/cargo PATH=/usr/local/cargo/bin:$PATH \
    CARGO_TERM_PROGRESS_WHEN=never
COPY --from=rust /usr/local/rustup /usr/local/rustup
COPY --from=rust /usr/local/cargo /usr/local/cargo
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates gcc g++ libc6-dev libclang-dev libssl-dev pkg-config \
 && rm -rf /var/lib/apt/lists/*
# Pinned as tools/frame/open-ontologies.sh: tag v2.2.0 at this commit, upstream lockfile.
ARG OO_COMMIT=fa0a10f2f8bdbd0d1d1b0f8863907576abe2a24c
RUN --mount=type=secret,id=ca_bundle,required=false \
    if [ -f /run/secrets/ca_bundle ]; then export GIT_SSL_CAINFO=/run/secrets/ca_bundle; fi; \
    git clone --quiet --depth 1 --branch v2.2.0 https://github.com/fabio-rovai/open-ontologies /src \
 && test "$(git -C /src rev-parse HEAD)" = "$OO_COMMIT"
WORKDIR /src
RUN --mount=type=secret,id=ca_bundle,required=false \
    --mount=type=cache,target=/usr/local/cargo/registry,id=mg-oo-registry \
    --mount=type=cache,target=/usr/local/cargo/git,id=mg-oo-git \
    --mount=type=cache,target=/src/target,id=mg-oo-target \
    if [ -f /run/secrets/ca_bundle ]; then export CARGO_HTTP_CAINFO=/run/secrets/ca_bundle GIT_SSL_CAINFO=/run/secrets/ca_bundle; fi; \
    cargo build --locked --release --bin open-ontologies \
 && cp target/release/open-ontologies /open-ontologies

FROM rust AS control-plane
ENV CARGO_TERM_PROGRESS_WHEN=never
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY crates crates
COPY connectors connectors
COPY apps/cli apps/cli
RUN --mount=type=secret,id=ca_bundle,required=false \
    --mount=type=cache,target=/usr/local/cargo/registry,id=mg-cp-registry \
    --mount=type=cache,target=/src/target,id=mg-cp-target \
    if [ -f /run/secrets/ca_bundle ]; then export CARGO_HTTP_CAINFO=/run/secrets/ca_bundle; fi; \
    cargo build --locked --release -p morrow-glow-control-plane \
 && cp target/release/morrow-glow-control-plane /morrow-glow-control-plane

# Debian 13, index digest checked 2026-12-24.
FROM gcr.io/distroless/cc-debian13:nonroot@sha256:147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd
COPY --from=control-plane /morrow-glow-control-plane /usr/local/bin/morrow-glow-control-plane
COPY --from=open-ontologies /open-ontologies /usr/local/bin/open-ontologies
USER 10030:10030
EXPOSE 8090
ENTRYPOINT ["/usr/local/bin/morrow-glow-control-plane"]
