// Screens of the application frame (roadmap "Re-plan 2026-12-22"). A screen
// without an href is planned: the menu shows it, disabled, so the layout can be
// judged with the full set before the screens exist. The Ontology screen
// (/ontology) is left out until v0.2.0 (founder, 2026-12-30).
export interface Screen {
    label: string;
    href?: string;
}

export const screens: Screen[] = [
    { label: 'Overview', href: '/overview' },
    { label: 'Catalog', href: '/catalog' },
    { label: 'Lineage', href: '/lineage' },
    { label: 'Model editor', href: '/editor' },
    { label: 'Pipelines', href: '/pipelines' },
    { label: 'Metrics', href: '/metrics' },
    { label: 'Agent audit', href: '/agent-audit' },
];
