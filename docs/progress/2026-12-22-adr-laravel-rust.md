# 2026-12-22: ADR-0017, Laravel Rust as the web application layer

- **What:** ADR-0017 (Proposed): the web UI in `apps/web` is a Laravel Rust application with Inertia pages in React and shadcn/ui, a client of the Control Plane's REST API; own Cargo project, minimal configuration, loopback only, its own cargo-deny scope. `GRAND_DESIGN.md` and ADR-0001 name it for `apps/web`.
- **Founder decisions 2026-12-22 (agent session):** skeleton screens only, design assets later; Laravel Rust as the base of the five-day frame after the spike; Rust 1.99.0 (#91); dependency checks of the web application limited to licenses, sources and advisories, the per-crate allowlist kept for the core; BSD-3-Clause, ISC, Zlib and CDLA-Permissive-2.0 allowed for it.
- **Evidence:** the spike in the ADR (built outside the repository; screenshots shown in the agent session).
- **Superseded:** #88 and #89 (Vite-only React application in `apps/web`); #87 (npm lockfile check) is used by the new application.
- **Next:** the application itself (skeleton, layout, Overview, one-command start), then the remaining screens of the frame.
- **PR:** see the pull request that adds this file.
- **Update 2026-12-22 (from the Rust skeleton, #93):** no database feature needed; 351 crates; cargo-deny on Linux and macOS targets; CDLA-Permissive-2.0 approved but not listed until needed; the `APP_URL` host check; the npm shipped-license question recorded as open.
- **Founder decision 2026-12-22 (agent session):** npm packages shipped in the build may also be ISC or BSD-3-Clause (for d3 under Recharts), after a comparison with the project's licensing concept, the alternatives (MIT-only charts, hand-written SVG) and the obligations; shadcn/ui in its Base UI variant, so 0BSD is not needed. Recorded in decisions 4 and 5.
