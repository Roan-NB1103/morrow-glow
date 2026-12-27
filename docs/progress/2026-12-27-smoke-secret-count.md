# Smoke test: init-secrets.sh writes nine values

- Found while running `deployments/compose/scripts/smoke-test.sh` for R0 step c: the check "init-secrets.sh adds missing values and keeps existing ones" expected 7 values, but local sign-in added `MG_CONTROL_PLANE_TOKEN` and `MG_WEB_APP_KEY`, so the script writes 9. The check failed on `main` too.
- Change: the expectation is 9, with a comment naming the nine.
- Evidence: the smoke test passes with the change (all checks `ok`).
- Waits on the founder: review.
