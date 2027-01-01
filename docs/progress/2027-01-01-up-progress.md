# `up`: choose what to install, one progress bar, the ontology in the background

- PR: not opened yet
- Summary: the first `up` asks what to install (Full install or a selection of Metrics and Ontology), shows the disk space and time, and shows one progress bar instead of the build's output. It ends without waiting for the ontology, whose installation goes on in the background; the web UI shows how far it is and uses it without a restart. Later runs ask nothing and build only what changed (ADR-0028).
- The Ontology page is back in the menu, marked *preview*, where the ontology is installed. The founder had it hidden until v0.2.0.
- Waits on the founder: the review, and whether prebuilt images may be published (ADR-0023, decision 8), which would shorten every first start.
