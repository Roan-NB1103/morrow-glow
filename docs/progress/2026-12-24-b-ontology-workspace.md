# 2026-12-24: ontology workspace (re-plan B1–B3)

Independent of the A1–P stack: based on `main` directly.

- **Graph (B1):** the Ontology screen shows classes and relations as a force-directed graph (d3-force, ISC, approved 2026-12-22; drawn with the project's own SVG), an inspector for the selected class and a class tree; asserted and inferred edges look different.
- **Reasoning and findings (B2–B3):** the Control Plane enables `onto_reason` (OWL 2 RL), `onto_lint`, `onto_enforce` (pack `generic`) and `onto_shacl` (founder decision 2026-12-24) with fixed arguments; each was checked with the network off to write nothing outside its throwaway data directory. `demo/ontology/shapes.ttl` holds the modelling rules. Findings (lint, enforce, SHACL, the catalog check) are listed with their source and severity.
- Not yet: links from a class to its catalog and lineage pages, label layout (B4).

Evidence: Control Plane tests pass with the fake engine and, with `MG_OPEN_ONTOLOGIES` set, with the pinned Open Ontologies (reasoning reaches its fixpoint; the draft ontology conforms except `Refund`, which lacks a description). Workspace: 143 Rust tests, clippy, fmt and pre-commit pass (2026-12-27, after merging `main`).
