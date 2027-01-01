import { Link } from '@inertiajs/react';
import { useEffect, useState } from 'react';

import { Button, buttonVariants } from '@/components/ui/button';
import { closeNews, find, readFeatures, useFeatures, useNews } from '@/lib/features';

const BUSY_MS = 3000; // as often as the progress is written (apps/cli/src/install.rs)

// What `morrow-glow up` still installs in the background, over every page, in
// the corner. The rest of the app can be used meanwhile.
export default function InstallProgress() {
    const ontology = find(useFeatures(), 'ontology');
    const news = useNews();
    const [small, setSmall] = useState(false);
    useEffect(() => {
        const abort = new AbortController();
        let timer = 0;
        const read = async () => {
            let again = false;
            try {
                again = find(await readFeatures(abort.signal), 'ontology')?.state === 'installing';
            } catch {
                // The pages say what does not answer; an installation that was seen goes on.
                again = news;
            }
            if (again && !abort.signal.aborted) timer = window.setTimeout(() => void read(), BUSY_MS);
        };
        void read();
        return () => {
            abort.abort();
            window.clearTimeout(timer);
        };
    }, [news]);

    if (ontology === undefined) return null;
    const { state } = ontology;
    const percent = ontology.percent ?? 0;
    if (state === 'installed' ? !news : state === 'not_installed') return null;

    if (small && state === 'installing')
        return (
            <Button
                variant="outline"
                className="fixed right-4 bottom-4 z-40 bg-card shadow-lg"
                onClick={() => setSmall(false)}
            >
                Ontology: {percent}%
            </Button>
        );
    return (
        <section
            aria-label="Installation"
            className="fixed right-4 bottom-4 z-40 w-80 max-w-[calc(100vw-2rem)] space-y-3 rounded-lg border bg-card p-4 text-sm shadow-lg"
        >
            {state === 'installing' && (
                <>
                    <div className="flex items-center justify-between gap-2">
                        <p className="font-medium">Installing the ontology</p>
                        <span className="text-muted-foreground tabular-nums">{percent}%</span>
                    </div>
                    <div
                        role="progressbar"
                        aria-label="Installing the ontology"
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={percent}
                        className="h-2 overflow-hidden rounded-full bg-muted"
                    >
                        <div className="h-full rounded-full bg-primary" style={{ width: `${percent}%` }} />
                    </div>
                    <div className="flex items-end justify-between gap-2">
                        <p className="text-muted-foreground">You can use everything else meanwhile.</p>
                        <Button size="sm" variant="ghost" onClick={() => setSmall(true)}>
                            Hide
                        </Button>
                    </div>
                </>
            )}
            {state === 'installed' && (
                <div role="status" className="space-y-3">
                    <p className="font-medium">The ontology is ready</p>
                    <div className="flex justify-end gap-2">
                        <Button size="sm" variant="ghost" onClick={closeNews}>
                            Close
                        </Button>
                        <Link href="/ontology" onClick={closeNews} className={buttonVariants({ size: 'sm' })}>
                            Open
                        </Link>
                    </div>
                </div>
            )}
            {(state === 'stopped' || state === 'failed') && (
                <div role="status" className="space-y-1">
                    <p className="font-medium">
                        {state === 'failed'
                            ? 'The ontology was not installed'
                            : 'The installation of the ontology stopped'}
                    </p>
                    <p className="text-muted-foreground">
                        Run <code className="font-mono text-xs">morrow-glow up</code> to continue it.
                        {state === 'failed' && ' The reason is in data/local/ontology.log.'}
                    </p>
                </div>
            )}
        </section>
    );
}
