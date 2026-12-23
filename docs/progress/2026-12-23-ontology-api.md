# 2026-12-23: Control Plane ontology endpoint through Open Ontologies

Frame day 4 (roadmap "Re-plan 2026-12-22": "Ontology screen on Open Ontologies (ADR-0003): a pinned release with its checksum, started by the Control Plane's ontology adapter as a child process over stdio, so it has no network port; read only"). The half-day time box held, so no sample data is needed. Stacked on the metrics endpoint (#105).

- `demo/ontology/retail.ttl`: a draft business ontology of the demo (12 classes, 15 properties, 143 triples), each class annotated with its Gold table and each property with its Gold column. Namespace `example.org` (RFC 2606) as a placeholder until D001.
- `GET /api/v1/ontology` (`crates/control-plane/src/ontology.rs`): starts `open-ontologies --data-dir <fresh dir> serve --tools-allow onto_load,onto_stats,onto_query` with an empty environment, speaks MCP over stdio, loads the Turtle inline and runs three fixed SPARQL queries; nothing from a request reaches the engine. 20 s limit for the whole exchange, 2 MiB file limit, the child is killed and its directory removed after each read; the answer is cached per file, engine and modification time.
- `tools/frame/open-ontologies.sh`: clones tag v2.2.0, refuses to build unless it is commit `fa0a10f2f8bdbd0d1d1b0f8863907576abe2a24c`, builds with `--locked` into `~/.cache/morrow-glow/`. A binary checksum is not pinned: a local build is not bit-reproducible across machines, so the source commit is the pin. `tools/frame/start.sh` uses the cached binary or `MG_OPEN_ONTOLOGIES`; without one the screen says the ontology is not configured.

Evidence:
- Build here: 19 min 38 s, release, default features; binary 60 MB, sha256 `fd6e3dd9189e6451e0af5493c8ad0247f0cfe74aabadbf26365f1f77f4224629` (this machine only).
- `tools/list` from the engine started this way lists only `onto_load`, `onto_query`, `onto_stats`; `ss -ltnpu` shows no listening socket of the engine; the endpoint answers the same 12 classes and 15 properties with the engine run under `unshare -rn` (no network at all).
- `cargo test -p morrow-glow-control-plane` with `MG_OPEN_ONTOLOGIES` set: 22 passed (5 new: the MCP exchange against a stand-in engine, not configured, engine that cannot start, options go together, the real engine on `retail.ttl`). Without the variable the real-engine test only prints that it did not run. clippy `-D warnings` and shellcheck clean.
- Upstream's 377 normal and build dependencies: MIT, Apache-2.0, ISC, Unicode-3.0, Unlicense (cargo metadata); Oxigraph crates from the author's fork, a git dependency pinned to a rev.

Waiting on the founder: the pin (v2.2.0, built from source, not shipped) and the draft ontology's content; the IRI namespace stays D001.

Limitations: hostile-RDF fixtures, SHACL and plan/apply/rollback contract tests (ADR-0003 validation plan) are W8; the CI does not run the real engine (20-minute build).
