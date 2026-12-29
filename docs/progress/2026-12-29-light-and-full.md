# 2026-12-29: Light and Full profiles; v1.0 is the Light playground (ADR-0023)

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/146
- Stacked on #145 (`docs/plan/estimate.md` and the practices record come from it).
- Summary: founder decision in the agent session on 2026-12-29 (option A). v1.0 is the Light playground on one computer (16 GB, Docker's default 8 GB; budget 1.5 GiB idle, 4 GiB peak); the Full profile (Kubernetes, cloud, external identity provider, high availability, optional engines) is the track after v1.0. ADR-0011's v1.0.0 must moves to Full; ADR-0010, ADR-0011, ADR-0012, the threat model, the design, the roadmap, the overview and the estimate are amended to match. Practices 1.6 added in both languages. Later the same day the founder added learning paths with automatic checks and prebuilt distribution (with the first-run time measured) to v1.0 (ADR-0023 decisions 7 to 9), after comparing how an open-source hands-on platform for cloud security presents itself.
- Evidence: Docker Desktop's default memory limit and WSL 2's default read in their documents on 2026-12-29; the memory figures are the measurements of #145. pre-commit (project vocabulary) passed.
- Waits on the founder: review. `docs/status.md` is updated at the milestone gate. Next: the budget measurement in the one-command test, the arm64 check, the concept map.
