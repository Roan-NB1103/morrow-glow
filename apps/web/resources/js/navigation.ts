// Screens of the application frame (roadmap "Re-plan 2026-12-22"). A screen
// without an href is planned: the menu shows it, disabled, so the layout can be
// judged with the full set before the screens exist.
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
    { label: 'Ontology', href: '/ontology' },
    { label: 'Metrics', href: '/metrics' },
    { label: 'Agent audit', href: '/agent-audit' },
];
