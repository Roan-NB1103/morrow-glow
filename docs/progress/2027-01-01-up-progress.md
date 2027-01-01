# `up`: choose what to install, one progress bar, the ontology in the background

- PR: not opened yet
- Summary: the first `up` asks what to install (Full install or a selection of Metrics and Ontology), shows the disk space and time, and shows one progress bar instead of the build's output. It ends without waiting for the ontology, whose installation goes on in the background; the web UI shows how far it is and uses it without a restart. Later runs ask nothing and build only what changed (ADR-0028).
- The Ontology page is back in the menu, marked *preview*, where the ontology is installed. The founder had it hidden until v0.2.0.
- Waits on the founder: the review, and whether prebuilt images may be published (ADR-0023, decision 8), which would shorten every first start.
- Evidence (4 processors): images from an empty cache 4 minutes, the ontology 11 minutes 17 seconds in the background, a second `up` 8 seconds. On a real stack: the web UI was used during the installation and showed the ontology without a restart; two `up` at once made one installation; `down` stopped it and the next `up` continued it. `deployments/compose/tests/one-command.sh` passes, with the background installation, `--with none` and a second `up` that builds nothing.
- Independent review: 11 defects, all fixed, among them `--rebuild` that left the product image out (now tested with a fake `docker`), a popup that stayed at "stopped", and narrow terminals.
- Not done: component tests for the popup; its states were checked once in Chromium. Not measured: 2 processors, arm64, a slow connection.
