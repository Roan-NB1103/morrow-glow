# Read-only storage user for query services

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/182
- Summary: `lakehouse-bootstrap` creates a RustFS user that may read the objects of the bucket `warehouse` and nothing else, with its own generated keys (roadmap "Re-plan 2026-12-24", decision 3; TM-E6). An existing installation gets the keys at its next `morrow-glow up`. Its first use is the SQL editor.
- Evidence: `smoke-test.sh`, 102 checks passed on 2026-12-30, among them: the user reads an object; a write, a delete, a list, a read from another bucket and an admin call are refused with 403.
- Waits on the founder: review.
