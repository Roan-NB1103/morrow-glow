# 2026-12-27: documentation for reading the code, project vocabulary, consolidated plan

Stacked on P (`claude/m4-p-one-command`): the pages describe the code of the A1–P stack.

- **Why:** the founder asked to consolidate the roadmap and the state so that the code can be read against the specification, and so that agents reading `AGENTS.md` answer questions about the project accurately.
- **`docs/architecture/`:** concept and architecture with each part marked implemented, partial or planned (one blue scale, storage grey); component trees; sequences of the implemented flows and of the planned ones (adding a dataset in four steps with a development build, changing a dataset, the query editor, environments from sign-in to promotion); table- and column-level lineage; every script's inputs, outputs and tests. Mermaid, every block parsed with mermaid 11 in Chromium.
- **Project vocabulary (S0):** `docs/knowledge/project.ttl` with `shapes.ttl`; `tools/knowledge_check.py` on every commit; SHACL-validated by the pinned Open Ontologies when present.
- **ADR-0021** environments dev, staging and prod: accepted by the founder on 2026-12-27.
- **README** (strength section after the unchanged opening; state table), **GRAND_DESIGN** (state column), **ROADMAP** (2026-12-27 re-plan: R0, environments, Registry, dataset steps), **AGENTS.md** 3.7 (read these pages first).
- Evidence: knowledge check 0 problems, its 9 unit tests, Control Plane ontology tests with the real engine (8 passed), pre-commit.
