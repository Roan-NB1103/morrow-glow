# 2026-12-22: shadcn/ui components on the Overview (`apps/web`)

- **What:** shadcn/ui in its Base UI variant, set up with its own CLI (`shadcn` 4.24.1: `init -b base -p nova`, then `add card badge button table`), and the Overview page rebuilt with those components (cards per layer, a badge for the environment, a problems table with an empty state, an outline Refresh button). `@/` resolves to `resources/js` in Vite, as in `tsconfig.json` and `components.json`.
- **Decision for the founder:** the shadcn/ui CLI stays a pinned dev dependency (as in shadcn/ui's own Base UI style definition), so the theme imports `shadcn/tailwind.css` and later components are added with `npx shadcn add`; the alternative, `shadcn eject`, would copy its CSS into the project and drop 228 build-time packages.
- **Changed after the CLI, by the project's rules:** no web font (the CLI adds Geist, OFL-1.1), no `lucide-react` until a component uses icons. The CLI's component files stay as written.
- **Environment:** the agent environment now allows `ui.shadcn.com` (founder approval 2026-12-22 in the agent session), which the CLI needs.
- **Stacked on #97** (license file).
- **Evidence:** `npm_lockfile.py check`: 439 packages (25 shipped), 0 findings; `vp check` and `vp build` pass, no network connection during either (`strace`); Rust tests 7 passed; with the Control Plane on the demo fixtures, desktop and iPhone 15 screenshots show the cards and table, no console errors, no request leaves 127.0.0.1, Refresh works; with the Control Plane stopped the page shows the "Control Plane unavailable" card.
- **PR:** see the pull request that adds this file.
