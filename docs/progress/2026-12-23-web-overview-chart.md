# 2026-12-23: Overview chart of the last dbt run

- **What:** the Overview page shows the newest dbt run's results per resource type (model, test, unit test) as stacked horizontal bars in four states: passed, warned, failed, skipped. The chart comes from shadcn/ui's `chart` component (Recharts 3.8.0, added by the pinned CLI); a "Show as table" view gives the same numbers.
- **Why:** the frame needs one real chart and indicator so the founder can judge the layout (re-plan 2026-12-22); the data is what the Control Plane's overview already returns (`results` of the dbt connector's job-run record).
- **Chart rules:** status colors are fixed (green, amber, red; skipped neutral gray), never reused for series; legend in the fixed state order; tooltip per bar; table view for anyone who cannot use the colors. The founder's palette replaces the colors later.
- **Lint:** the CLI-written `components/ui/chart.tsx` builds keys from Recharts' loosely typed payload; the rule `typescript/restrict-template-expressions` is off for `components/ui/**` only, so the components stay as written.
- **Evidence:** lockfile check 473 packages (61 shipped), 0 findings; `vp check` and `vp build` pass; Playwright on the demo fixtures (desktop and iPhone 15): legend "Passed, Warned, Failed, Skipped", table model 14 / test 116 / unit test 3 passed, tooltip per bar, no console errors, no other hosts.
- **PR:** see the pull request that adds this file.
