# 2026-12-30: the license watch accepts the recorded words of a source

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/172
- Summary: the online license watch failed on `psycopg2-binary` 2.9.13, because its PyPI metadata says "LGPL with exceptions" and the inventory records the SPDX reading, `LGPL-3.0-or-later`. The license did not change: 2.9.10, 2.9.12 and 2.9.13 say the same, and the founder accepted it on 2026-12-29. An entry can now record the source's exact words in `upstream_license`; any other answer still fails.
- Why now: `license-watch.yml` is staged; its weekly run would have failed from the first week.
- Evidence: see the PR.
- Waits on the founder: review.
