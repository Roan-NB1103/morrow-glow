# age from Ubuntu 24.04's signed archive (spike only; the version is printed by run.sh).
FROM ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends age >/dev/null && rm -rf /var/lib/apt/lists/*
USER 65534:65534
