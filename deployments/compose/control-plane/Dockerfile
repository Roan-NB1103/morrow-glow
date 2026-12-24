# syntax=docker/dockerfile:1
# The Control Plane image for the Playground (compose.control-plane.yaml):
# the Control Plane and the pinned Open Ontologies (ADR-0003), both built
# from source here, so the image is the same on Linux and macOS hosts.
# Runtime: distroless cc (glibc, no shell, no package manager), non-root.
# Build context: the repository root (scripts/control-plane.sh).

# Rust 1.99.0 on Debian trixie, index digest checked 2026-12-24 (rust-toolchain.toml).
FROM rust:1.99.0-slim-trixie@sha256:2752b332db73fdbb7dc576f06c82ed1f312005784ef913d7e04a28f5f55dc581 AS rust
ENV CARGO_TERM_PROGRESS_WHEN=never

FROM rust AS open-ontologies
# Pinned as tools/frame/open-ontologies.sh: tag v2.2.0 at this commit, upstream lockfile.
ARG OO_COMMIT=fa0a10f2f8bdbd0d1d1b0f8863907576abe2a24c
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates clang && rm -rf /var/lib/apt/lists/*
RUN git clone --quiet --depth 1 --branch v2.2.0 https://github.com/fabio-rovai/open-ontologies /src \
 && test "$(git -C /src rev-parse HEAD)" = "$OO_COMMIT"
WORKDIR /src
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/src/target,id=mg-oo-target \
    cargo build --locked --release --bin open-ontologies \
 && cp target/release/open-ontologies /open-ontologies

FROM rust AS control-plane
WORKDIR /src
COPY Cargo.toml Cargo.lock rust-toolchain.toml ./
COPY crates crates
COPY connectors connectors
COPY apps/cli apps/cli
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/src/target,id=mg-cp-target \
    cargo build --locked --release -p morrow-glow-control-plane \
 && cp target/release/morrow-glow-control-plane /morrow-glow-control-plane

# Debian 13, index digest checked 2026-12-24.
FROM gcr.io/distroless/cc-debian13:nonroot@sha256:147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd
COPY --from=control-plane /morrow-glow-control-plane /usr/local/bin/morrow-glow-control-plane
COPY --from=open-ontologies /open-ontologies /usr/local/bin/open-ontologies
USER 10030:10030
EXPOSE 8090
ENTRYPOINT ["/usr/local/bin/morrow-glow-control-plane"]
