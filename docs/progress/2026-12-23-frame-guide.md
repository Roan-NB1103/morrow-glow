# 2026-12-23: Frame operating guide, screenshots and clean-clone run

Frame day 5, last part. Stacked on the Agent audit screen (#109).

- `docs/frame/guide.md`: start and stop, variables, each screen with its data source (recorded and sample data named as such), troubleshooting, the frame's limits. README and `apps/web/README.md` point to it.
- `docs/frame/screenshots/`: the six screens, desktop (1280 px, full page) and phone (393 px, first screen), 1.1 MB in all.

Clean-clone run (evidence for the whole frame): a fresh `git clone` into an empty directory; `claude/m4-web-agent-audit` (#104, #106, #108, #109) and `claude/m4-ontology-api` (#103, #105, #107) merged locally without conflict (not pushed); `MG_OPEN_ONTOLOGIES=<pinned build> tools/frame/start.sh` built everything and served. Playwright visited all six screens on desktop and phone: 12 of 12 answered 200, no error card, no console error, no request off 127.0.0.1. SIGTERM to the start script stopped both servers.
