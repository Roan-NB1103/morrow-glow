// Screens of the application frame (roadmap "Re-plan 2026-12-22"). A screen
// without an href is planned: the menu shows it, disabled, so the layout can be
// judged with the full set before the screens exist. A screen of an optional
// feature can be opened once the feature is installed.
import type { Feature } from '@/lib/features';

export interface Screen {
    label: string;
    href?: string;
    feature?: Feature['name'];
    /** Shown beside the label: the screen works, its content is not final. */
    preview?: boolean;
}

export const screens: Screen[] = [
    { label: 'Overview', href: '/overview' },
    { label: 'Catalog', href: '/catalog' },
    { label: 'Lineage', href: '/lineage' },
    { label: 'Model editor', href: '/editor' },
    { label: 'Pipelines', href: '/pipelines' },
    { label: 'Metrics', href: '/metrics', feature: 'metrics' },
    { label: 'Ontology', href: '/ontology', feature: 'ontology', preview: true },
    { label: 'Agent audit', href: '/agent-audit' },
];
