// Screens of the application frame (roadmap "Re-plan 2026-12-22"). A screen
// without an href is planned: the menu shows it, disabled, so the layout can be
// judged with the full set before the screens exist. A screen of an optional
// feature can be opened once the feature is installed.
import type { Feature } from '@/lib/features';

export interface Screen {
    label: string;
    /** Lines of a 24 by 24 icon. */
    icon: string;
    href?: string;
    feature?: Feature['name'];
    /** Shown beside the label: the screen works, its content is not final. */
    preview?: boolean;
}

export const screens: Screen[] = [
    { label: 'Overview', icon: 'M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z', href: '/overview' },
    {
        label: 'Catalog',
        icon: 'M4 6c0-3 16-3 16 0s-16 3-16 0M4 6v12c0 3 16 3 16 0V6M4 12c0 3 16 3 16 0',
        href: '/catalog',
    },
    { label: 'Lineage', icon: 'M3 9h5v6H3zM16 3h5v6h-5zM16 15h5v6h-5zM8 12h4M16 6h-4v12h4', href: '/lineage' },
    { label: 'Model editor', icon: 'M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16', href: '/editor' },
    { label: 'Pipelines', icon: 'M2 7h6c6 0 2 10 8 10h6M19 14l3 3-3 3M2 17h4M16 7h6', href: '/pipelines' },
    { label: 'Metrics', icon: 'M4 4v16h16M8 15l4-5 3 3 5-7', href: '/metrics', feature: 'metrics' },
    {
        label: 'Ontology',
        icon: 'M12 3a3 3 0 1 0 0 6 3 3 0 0 0 0-6M5 15a3 3 0 1 0 0 6 3 3 0 0 0 0-6M19 15a3 3 0 1 0 0 6 3 3 0 0 0 0-6M10.5 8.5l-4 7M13.5 8.5l4 7M8 18h8',
        href: '/ontology',
        feature: 'ontology',
        preview: true,
    },
    { label: 'Agent audit', icon: 'M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6zM9 12l2 2 4-4', href: '/agent-audit' },
];
