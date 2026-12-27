# Frame start script: ports from config/defaults.env

- PR: https://github.com/Roan-NB1103/morrow-glow/pull/128
- Summary: `tools/frame/start.sh` (developers' frame from source) read the Control Plane's and the web UI's ports as bare 8090 and 8000, missed in #125. It now reads them from `config/defaults.env`; the frame's web port beside the Playground is the web UI's port plus one, as before (8001).
- Evidence (measured 2026-12-27): shellcheck clean; the script started and the Control Plane answered `/api/v1/health` with 200 on 8090 and the web UI `/up` with 200 on 8000; stopped afterwards.
- Open: the script's local numbers (token length, retries, log lines) are named with the rest of the shell scripts' local values.
- Waits on the founder: review.
