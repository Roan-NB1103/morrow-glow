# ADR-0030: One design system for the web UI, the website and the README

- Status: Proposed (2027-01-02). The brand (names, colors, fonts, dark by default) is the founder's, given in the agent session on 2027-01-02; on the same day the founder approved the shown name (decision 1), the SIL Open Font License (decision 4) and the colors changed for contrast (decision 5). Decisions 3 and 6 are the agent's proposal and are accepted with the merge.
- Date: 2027-01-02
- Deciders: founder
- Related: ADR-0017 (web UI; this replaces its "system fonts only"), ADR-0029 (website), D001 (the name; still open)

## Context

The web UI and the website had neutral placeholder colors, each in its own style sheet. The founder gave the brand: *Retro Tropical × Digital Sunrise*, a palette for dark and light, three fonts, a banner, and rules for their use.

## Decision

1. **The shown name is MorrowGlow**; `morrow-glow` stays the name of the repository, the command, the packages and the images.
2. **Dark is the default**, whatever the system's setting; the reader can switch to light, and the browser remembers it.
3. **One source, `brand/`**: `brand.css` (colors, fonts, gradients), the sign and the font files. The web UI imports it when it is built; the website copies it when it is exported. The exceptions are two colors of SQL words, the log's levels, and places that cannot read a CSS variable (the progress bar, the website's first diagram, the ontology graph).
4. **Three fonts, served from our own files**: Space Grotesk, Inter and JetBrains Mono, Latin letters only (114 KB together). Japanese uses the system's fonts. They are under the **SIL Open Font License 1.1**, a license that is new to this repository: it allows bundling and redistribution with software, asks that its text go with the fonts, and does not apply to the rest of the product.
5. **Contrast comes before the exact color.** Where a given pair stays below 4.5:1 for text (WCAG 2.2), the nearest darker or lighter step of the same hue is used. The changed values are listed in [`design-system.md`](../design-system.md#changed-for-contrast).
6. **The colors of a chart are steps of the brand's hues** in an order that keeps neighbours apart for color-blind readers.

## Consequences

- A change of the brand is a change of one file. The ontology graph, drawn in SVG with its own constants, repeats twelve dark values.
- People who have set their system to light now see dark first.
- The name is used before the trademark check of D001 is done.

## Alternatives

- **Fonts from Google Fonts.** No files to keep, but every visitor's browser would call another host (against ADR-0017 and ADR-0029).
- **System fonts.** No license and no download, but the brand's fonts are part of what the founder asked for.
- **An icon library.** Eight icons drawn as single paths need none.
