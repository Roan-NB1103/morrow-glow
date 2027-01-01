# syntax=docker/dockerfile:1
# The pinned Open Ontologies (ADR-0003), compiled from source: one binary,
# taken out with `--target engine --output` (scripts/images.sh ontology) into
# a directory that the Control Plane's container mounts read-only. Apart from
# the product image, because it takes longer to compile than everything else
# together: `morrow-glow up` does so in the background. Its glibc is older
# than that of the product image, where it runs. Needs no file of the
# repository.
# cargo draws its progress bar, which `morrow-glow` reads from the build's
# output.
#
# Behind a TLS-intercepting proxy, pass its CA bundle as the optional build
# secret `ca_bundle`; the build steps use it, no layer keeps it.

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
# One processor stays free for the services that already run.
RUN --mount=type=secret,id=ca_bundle,required=false \
    --mount=type=cache,target=/usr/local/cargo/registry,id=mg-oo-registry \
    --mount=type=cache,target=/usr/local/cargo/git,id=mg-oo-git \
    --mount=type=cache,target=/src/target,id=mg-oo-target \
    if [ -f /run/secrets/ca_bundle ]; then export CARGO_HTTP_CAINFO=/run/secrets/ca_bundle GIT_SSL_CAINFO=/run/secrets/ca_bundle; fi; \
    CARGO_TERM_PROGRESS_WHEN=always CARGO_TERM_PROGRESS_WIDTH=100 cargo build --jobs -1 --locked --release --bin open-ontologies \
 && cp target/release/open-ontologies /open-ontologies

FROM scratch AS engine
COPY --from=open-ontologies /open-ontologies /open-ontologies
