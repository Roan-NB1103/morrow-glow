/** The screens of the application frame (roadmap "Re-plan 2026-12-22"). */
export interface Section {
  id: string;
  label: string;
  /** False until the screen exists; the navigation shows it as planned. */
  ready: boolean;
}

export const SECTIONS: readonly Section[] = [
  { id: "overview", label: "Overview", ready: true },
  { id: "catalog", label: "Catalog", ready: false },
  { id: "lineage", label: "Lineage", ready: false },
  { id: "ontology", label: "Ontology", ready: false },
  { id: "metrics", label: "Metrics", ready: false },
  { id: "audit", label: "Agent audit", ready: false },
];

/** The section named by a location hash such as "#/catalog"; Overview otherwise. */
export function sectionOf(hash: string): Section {
  const id = hash.replace(/^#\/?/, "");
  return SECTIONS.find((s) => s.id === id) ?? (SECTIONS[0] as Section);
}
