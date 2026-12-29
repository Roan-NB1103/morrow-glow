# 2026-12-29: ADR-0021 amendment, how pipeline runs start, and unsaved edits

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/140 (draft)
- Summary: approved by the founder in the agent session on 2026-12-29 and recorded as ADR-0021 decisions 16 and 17:
  - runs in dev start in a warm editing session (one per user, browser and pipeline, kept by a lease); runs in staging and prod start in a new container each;
  - one draft per user and pipeline, shared across browsers;
  - the Docker API is reached only through a filter of our own that reads each request;
  - the license CNRI-Python is accepted for `regex` (needed by `dagster-docker`);
  - every editing screen asks before the browser discards unsaved edits, and asks the same in the application's own dialog on in-app navigation.
- Evidence: measurements of 2026-12-28 in `spikes/e2-run-launcher/README.md`; browser behaviour from MDN (`beforeunload`) and the Chrome blog (timer throttling); the CNRI-Python text from SPDX and from the Python 3.13 `LICENSE.txt` in the pipeline image (checked 2026-12-28 and 2026-12-29).
- Waits on the founder: review of this PR.
