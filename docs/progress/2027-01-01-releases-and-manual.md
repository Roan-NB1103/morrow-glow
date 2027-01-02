# Releases page, manual and Japanese pages for v0.1.0

- PR: not opened yet; branch `claude/v01-docs-releases`
- Summary (founder's request in the agent session, 2027-01-01): the README opens with v0.1.0; `docs/releases.md` lists each version's topics with pictures and is continued with every version; `docs/manual.md` leads from the start to a saved chart. README, releases and manual exist in Japanese too, linked both ways.
- The concept, restated by the founder on 2027-01-01 (ADR-0027, changes ADR-0023): a learning playground for engineers, who use, build and operate the stack in their own sandbox; v1.0.0 is Light, v2.0.0 is Full. The README leads with it; `GRAND_DESIGN.md`, the roadmap, the estimate and the architecture overview follow.
- The Japanese pages were rewritten after the founder's review of their language.
- Brought up to date: `docs/status.md` (what v0.1.0 holds and what is open; its pictures of 2026-12-11 are replaced by a link to the architecture overview, and the two picture files are deleted), the README's state table, the prerequisites (Buildx, which the founder's own start showed to be missing), the map of documents.
- Evidence:
  - the seven pictures were taken from the running demo on 2026-12-30 and 2026-12-31, synthetic data only, reduced to 1,366 pixels and 128 colours, without metadata;
  - the names of buttons and fields were compared with the code of the pages; `project-documents` and pre-commit pass.
- Independent review (read only; tried to refute five claims). Support before the changes: the manual's steps work 90 %, the features are described truly 90 %, both languages say the same 88 %, nothing untested is stated as tested 75 %, simplest structure 80 %. Changed because of it: what the catalog shows; the ratio example divided all orders' amount by the paid orders only; the note that the metric form and saving a chart were not tried in a browser; two pictures; the start commands are no longer repeated in the releases pages.
- Not done: the manual was not followed step by step in a browser by the agent; the founder is doing these steps now. Pictures of an own metric, a ratio and a saved chart are missing until then.
- Found while writing, to be fixed in code: `up` does not check for Buildx; the link "Define a metric" in the editor shows only right after a run on the same page.
- Waits on the founder: the review; the screens of #190.
