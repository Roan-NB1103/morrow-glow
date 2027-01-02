import { Link, router, usePage } from '@inertiajs/react';
import { type ReactNode, useEffect, useState } from 'react';

import { find, useFeatures } from '@/lib/features';

import ActivityBar from '../components/ActivityBar';
import Brand from '../components/Brand';
import InstallProgress from '../components/InstallProgress';
import ThemeButton from '../components/ThemeButton';
import { type Screen, screens } from '../navigation';

interface Props {
    title: string;
    actions?: ReactNode;
    children: ReactNode;
    /** The run and the save that the page itself shows. */
    shownRun?: string | null;
    shownSave?: number | null;
}

/** Why a screen cannot be opened yet, in a word or two; null when it can. */
function closed(screen: Screen, features: ReturnType<typeof useFeatures>): string | null {
    if (screen.href === undefined) return 'planned';
    if (screen.feature === undefined || features === null) return null;
    const feature = find(features, screen.feature);
    if (feature === undefined || feature.state === 'installed') return null;
    return feature.state === 'installing' ? `${feature.percent ?? 0}%` : 'not installed';
}

function Icon({ lines }: { lines: string }) {
    return (
        <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="size-4.5 shrink-0"
            aria-hidden="true"
        >
            <path d={lines} />
        </svg>
    );
}

function Navigation({ current, onNavigate }: { current: string; onNavigate?: () => void }) {
    const features = useFeatures();
    return (
        <ul className="space-y-1">
            {screens.map((screen) => (
                <li key={screen.label}>
                    {screen.href === undefined || closed(screen, features) !== null ? (
                        <span
                            aria-disabled="true"
                            className="flex items-center gap-3 rounded-md px-3 py-2 text-sm text-muted-foreground"
                        >
                            <Icon lines={screen.icon} />
                            {screen.label}
                            <span className="ml-auto text-xs">{closed(screen, features)}</span>
                        </span>
                    ) : (
                        <Link
                            href={screen.href}
                            onClick={onNavigate}
                            aria-current={current.startsWith(screen.href) ? 'page' : undefined}
                            className="relative flex items-center gap-3 rounded-md px-3 py-2 text-sm text-muted-foreground before:absolute before:inset-y-2 before:left-0 before:w-0.5 before:rounded-full hover:bg-accent hover:text-foreground aria-[current=page]:bg-primary/12 aria-[current=page]:font-medium aria-[current=page]:text-foreground aria-[current=page]:before:bg-primary aria-[current=page]:[&_svg]:text-primary"
                        >
                            <Icon lines={screen.icon} />
                            {screen.label}
                            {screen.preview && <span className="ml-auto text-xs text-muted-foreground">preview</span>}
                        </Link>
                    )}
                </li>
            ))}
        </ul>
    );
}

/** dbt's own documentation site of the project, which needs the whole window. */
function DbtDocs() {
    return (
        <a
            href="/dbt-docs/index.html"
            target="_blank"
            rel="noopener"
            className="mt-4 flex items-center gap-3 border-t px-3 pt-4 pb-2 text-sm text-muted-foreground hover:text-foreground"
        >
            <Icon lines="M14 4h6v6M20 4l-9 9M18 14v6H4V6h6" />
            <span>
                dbt docs
                <span className="block text-xs">opens in a new tab</span>
            </span>
        </a>
    );
}

// Common frame of every page: navigation on the left from the md breakpoint,
// a menu button with a drawer below it, and a header with the page's title and
// actions, in the brand's colors (docs/design-system.md).
export default function AppLayout({ title, actions, children, shownRun = null, shownSave = null }: Props) {
    const { url } = usePage();
    const [menuOpen, setMenuOpen] = useState(false);

    useEffect(() => {
        if (!menuOpen) return;
        const close = (event: KeyboardEvent) => event.key === 'Escape' && setMenuOpen(false);
        document.addEventListener('keydown', close);
        return () => document.removeEventListener('keydown', close);
    }, [menuOpen]);

    return (
        <div className="min-h-screen bg-sidebar text-foreground md:flex">
            <a
                href="#content"
                className="sr-only focus:not-sr-only focus:absolute focus:m-2 focus:bg-background focus:p-2"
            >
                Skip to content
            </a>
            <aside className="hidden w-60 shrink-0 border-r bg-card p-4 md:block">
                <Brand className="mb-6 px-3" />
                <nav aria-label="Main">
                    <Navigation current={url} />
                    <DbtDocs />
                </nav>
                <a href="/build/licenses.md" className="mt-6 block px-3 text-xs text-muted-foreground hover:underline">
                    Third-party licenses
                </a>
            </aside>
            <div className="min-w-0 flex-1">
                <div aria-hidden className="sunrise-line h-0.5" />
                <header className="flex items-center gap-3 border-b bg-card px-4 py-3 md:px-6 md:py-4">
                    <button
                        type="button"
                        aria-expanded={menuOpen}
                        aria-controls="mobile-menu"
                        onClick={() => setMenuOpen(!menuOpen)}
                        className="rounded-md border border-input px-2.5 py-1.5 text-sm md:hidden"
                    >
                        Menu
                    </button>
                    <div className="min-w-0 flex-1">
                        <Brand className="text-sm md:hidden" />
                        <h1 className="truncate text-xl font-semibold">{title}</h1>
                    </div>
                    {actions}
                    <ThemeButton />
                    <button
                        type="button"
                        onClick={() => router.post('/sign-out')}
                        className="rounded-md px-2.5 py-1.5 text-sm text-muted-foreground hover:bg-accent"
                    >
                        Sign out
                    </button>
                </header>
                {menuOpen && (
                    <nav id="mobile-menu" aria-label="Main" className="border-b bg-card p-4 md:hidden">
                        <Navigation current={url} onNavigate={() => setMenuOpen(false)} />
                        <DbtDocs />
                        <a
                            href="/build/licenses.md"
                            className="mt-4 block px-3 text-xs text-muted-foreground hover:underline"
                        >
                            Third-party licenses
                        </a>
                    </nav>
                )}
                <ActivityBar except={shownRun} exceptSave={shownSave} />
                <main id="content" className="space-y-6 p-4 md:p-6">
                    {children}
                </main>
            </div>
            <InstallProgress />
        </div>
    );
}
