# 2026-12-29: ADR-0021 amendment, how pipeline runs start, and unsaved edits
lso approved the same day: one draft per user and pipeline across browsers, and the same question on in-app navigation./

lso approved the same day: one draft per user and pipeline across browsers, and the same question on in-app navigation./
- PR: https://github.com/Roan-NB1103/morrow-glow/pull/140 (draft)
lso approved the same day: one draft per user and pipeline across browsers, and the same question on in-app navigation./
- Summary: the founder approved in the agent session (2026-12-29) that runs in dev start in a warm editing session (one per user, browser and pipeline, kept by a lease) and runs in staging and prod in a new container each; and that every editing screen asks before the browser discards unsaved edits. Recorded as ADR-0021 decisions 16 and 17.
lso approved the same day: one draft per user and pipeline across browsers, and the same question on in-app navigation./
- Evidence: measurements of 2026-12-28 in `spikes/e2-run-launcher/README.md`; browser behaviour from MDN (`beforeunload`) and the Chrome blog (timer throttling), checked 2026-12-28 and 2026-12-29.
lso approved the same day: one draft per user and pipeline across browsers, and the same question on in-app navigation./
- Waits on the founder: how the daemon and the session starter reach the Docker API; the license CNRI-Python (`regex`).
lso approved the same day: one draft per user and pipeline across browsers, and the same question on in-app navigation./
