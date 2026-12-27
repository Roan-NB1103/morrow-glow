# 2026-12-24: Local sign-in (re-plan A2)

Stacked on A1 (the Control Plane in the Playground's Compose).

- **Per-install access token** (ADR-0011, Local mode): the Control Plane refuses to start without `--token-file` (loopback alone is not authentication, TM-C3) and answers 401 with `WWW-Authenticate: Bearer` on every route but `/api/v1/health`. The file must not be readable by others; the comparison takes constant time; the token's `Debug` prints `<redacted>`. OpenAPI: `localToken` bearer scheme, health open.
- **Web UI sign-in:** `/sign-in` takes the token once; the session id is regenerated at sign-in and the session invalidated at sign-out. Session and XSRF cookies are `SameSite=Strict`, the session cookie `HttpOnly`; the token never reaches the browser again. Every page needs a session; a Host header that is not loopback (or listed in `WEB_ALLOWED_HOSTS`) gets 400.
- **Playground:** `init-secrets.sh` generates `MG_CONTROL_PLANE_TOKEN`; a one-shot job (`control-plane-secrets`) copies it into a volume as a 0400 file of the Control Plane's user, because Compose can hand a secret from the environment only to a container with a writable root file system. `control-plane.sh token` prints it for the sign-in. `tools/frame/start.sh` generates one token per machine (`~/.config/morrow-glow/frame-token`, 0600) and never prints it.

Evidence: Control Plane tests 28 passed, web tests 22 passed, clippy and `vp check` clean. Playwright: unsigned visits go to `/sign-in`, a wrong token is refused, the right one leads to the Overview, cookies hold no token, sign-out ends the session; no page errors. Compose end-to-end test (`deployments/compose/tests/control-plane.sh`): 18 of 18 checks pass, among them 401 without the token, the health check open, and the token in no container's configuration (`docker inspect`).

Limitations: one shared token, no users or roles (ADR-0011's OIDC mode is planned); the token is rotated by editing `secrets/compose.env` and restarting.
