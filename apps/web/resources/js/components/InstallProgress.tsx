import { Link } from '@inertiajs/react';
import { useEffect } from 'react';

import { Button, buttonVariants } from '@/components/ui/button';
import { type Feature, find, hide, readFeatures, useFeatures, useHidden, useNews } from '@/lib/features';

const BUSY_MS = 3000; // as often as the progress is written (apps/cli/src/install.rs)
// After an installation stopped, or without an answer: `morrow-glow up` may go on with it.
const IDLE_MS = 15_000;

const MESSAGES: Partial<Record<Feature['state'], string>> = {
    installed: 'The ontology is ready',
    failed: 'The ontology was not installed',
    stopped: 'The installation of the ontology stopped',
};

// What `morrow-glow up` still installs in the background, over every page, in
// the corner. The rest of the app can be used meanwhile.
export default function InstallProgress() {
    const ontology = find(useFeatures(), 'ontology');
    const news = useNews();
    const hidden = useHidden();
    useEffect(() => {
        const abort = new AbortController();
        let timer = 0;
        const read = async () => {
            let wait: number | null = IDLE_MS;
            try {
                const state = find(await readFeatures(abort.signal), 'ontology')?.state;
                if (state === 'installing') wait = BUSY_MS;
                else if (state !== 'stopped' && state !== 'failed') wait = null;
            } catch {
                // The pages say what does not answer.
            }
            if (wait !== null && !abort.signal.aborted) timer = window.setTimeout(() => void read(), wait);
        };
        void read();
        return () => {
            abort.abort();
            window.clearTimeout(timer);
        };
    }, []);

    const state = ontology?.state;
    const percent = ontology?.percent ?? 0;
    const shown = state !== undefined && state !== 'not_installed' && (state !== 'installed' || news);
    const message = shown ? MESSAGES[state] : undefined;
    return (
        <>
            {/* Always there, so that a screen reader says what changes in it. */}
            <p role="status" className="sr-only">
                {message}
            </p>
            {shown && hidden === state && state === 'installing' && (
                <Button
                    variant="outline"
                    className="fixed right-4 bottom-4 z-40 bg-card shadow-lg"
                    onClick={() => hide(null)}
                >
                    Ontology: {percent}%
                </Button>
            )}
            {shown && hidden !== state && <Card state={state} percent={percent} />}
        </>
    );
}

function Card({ state, percent }: { state: Feature['state']; percent: number }) {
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
                        <Button size="sm" variant="ghost" onClick={() => hide(state)}>
                            Hide
                        </Button>
                    </div>
                </>
            )}
            {state === 'installed' && (
                <div className="space-y-3">
                    <p className="font-medium">{MESSAGES[state]}</p>
                    <div className="flex justify-end gap-2">
                        <Button size="sm" variant="ghost" onClick={() => hide(state)}>
                            Close
                        </Button>
                        <Link href="/ontology" onClick={() => hide(state)} className={buttonVariants({ size: 'sm' })}>
                            Open
                        </Link>
                    </div>
                </div>
            )}
            {(state === 'stopped' || state === 'failed') && (
                <div className="space-y-1">
                    <p className="font-medium">{MESSAGES[state]}</p>
                    <p className="text-muted-foreground">
                        Run <code className="font-mono text-xs">morrow-glow up</code> to continue it.
                        {state === 'failed' && ' The reason is in data/local/ontology.log.'}
                    </p>
                    <div className="flex justify-end">
                        <Button size="sm" variant="ghost" onClick={() => hide(state)}>
                            Close
                        </Button>
                    </div>
                </div>
            )}
        </section>
    );
}
