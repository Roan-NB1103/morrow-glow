import { Link, router } from '@inertiajs/react';
import { type ReactNode, useEffect } from 'react';

import { Button } from '@/components/ui/button';
import {
    forgetNotStarted,
    forgetSave,
    isActive,
    isNews,
    markSeen,
    readRuns,
    reopen,
    type Save,
    useActivity,
    useCancel,
} from '@/lib/activity';
import { ApiError } from '@/lib/editor';
import { duration, type Run, StatusBadge } from '@/lib/runs';
import { fullName } from '@/lib/sqlText';

/** While a run is active, as the run's own page; else a run that a schedule or a command started shows in time. */
const BUSY_MS = 3000;
const IDLE_MS = 30_000;
const SHOWN_MAX_COUNT = 3; // more would push the page down; the run list has them all

const nameOf = (run: Run) => run.model ?? run.pipeline.title ?? 'Run';

function Row({ children }: { children: ReactNode }) {
    return <li className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 md:px-6">{children}</li>;
}

function RunRow({ run }: { run: Run }) {
    const { cancel, asked, problem } = useCancel(run.id);
    return (
        <Row>
            <StatusBadge status={run.status} />
            <span className="min-w-0 truncate font-medium">{nameOf(run)}</span>
            <span className="text-muted-foreground tabular-nums">{duration(run)}</span>
            {problem !== null && <span className="text-destructive">Not canceled: {problem}</span>}
            <span className="ml-auto flex items-center gap-3">
                <Link className="underline underline-offset-2" href={`/pipelines/runs/${run.id}`}>
                    {isActive(run) ? 'Watch the log' : 'Open the log'}
                </Link>
                {!isActive(run) ? (
                    <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Close: ${nameOf(run)}`}
                        onClick={() => markSeen(run.id)}
                    >
                        Close
                    </Button>
                ) : (
                    run.status !== 'canceling' && (
                        <Button
                            size="sm"
                            variant="outline"
                            disabled={asked}
                            aria-label={`Cancel the run of ${nameOf(run)}`}
                            onClick={() => void cancel()}
                        >
                            Cancel
                        </Button>
                    )
                )}
            </span>
        </Row>
    );
}

const SAVE_WORDS = {
    saving: 'Saving',
    saved: 'Saved',
    failed: 'Not saved:',
    unknown: 'Not known whether it was saved:',
};

function SaveRow({ save }: { save: Save }) {
    return (
        <Row>
            <span className={save.status === 'failed' || save.status === 'unknown' ? 'text-destructive' : undefined}>
                {SAVE_WORDS[save.status]}
            </span>
            <span className="min-w-0 truncate font-mono text-xs">{fullName(save.model)}</span>
            {save.problem !== null && <span className="w-full break-words whitespace-pre-wrap">{save.problem}</span>}
            {save.status !== 'saving' && (
                <span className="ml-auto flex items-center gap-3">
                    <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                            reopen(save);
                            if (window.location.pathname !== '/editor') router.visit('/editor');
                        }}
                    >
                        {save.status === 'saved' ? 'Open the model' : 'Open the SQL'}
                    </Button>
                    <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`Close: ${fullName(save.model)}`}
                        onClick={() => forgetSave(save.id)}
                    >
                        Close
                    </Button>
                </span>
            )}
        </Row>
    );
}

// Saves and runs in progress, and those that ended until the person closes
// them, on every page. `except` is the run, and `exceptSave` whether the save,
// that the page itself shows.
export default function ActivityBar({ except, exceptSave }: { except: string | null; exceptSave: number | null }) {
    const { saves, notStarted, runs, seen } = useActivity();
    useEffect(() => {
        const abort = new AbortController();
        let timer = 0;
        const read = async () => {
            window.clearTimeout(timer);
            let next = IDLE_MS;
            try {
                if ((await readRuns(abort.signal)).some(isActive)) next = BUSY_MS;
            } catch (e) {
                // The pages say what does not answer; here the last state stays.
                if (abort.signal.aborted || (e instanceof ApiError && e.code === 'signed_out')) return;
            }
            if (!abort.signal.aborted) timer = window.setTimeout(() => void read(), next);
        };
        const again = () => document.visibilityState === 'visible' && void read();
        void read();
        document.addEventListener('visibilitychange', again);
        return () => {
            abort.abort();
            window.clearTimeout(timer);
            document.removeEventListener('visibilitychange', again);
        };
    }, [except]); // read at once when the page starts a run

    const shownRuns = runs.filter((run) => run.id !== except && (isActive(run) || isNews(run, seen)));
    const shownSaves = saves.filter((save) => save.id !== exceptSave);
    if (shownRuns.length + shownSaves.length + notStarted.length === 0) return null;
    const more = shownRuns.length - SHOWN_MAX_COUNT;
    return (
        <section aria-label="Activity" aria-live="polite" className="border-b bg-card text-sm">
            <ul className="divide-y">
                {shownSaves.map((save) => (
                    <SaveRow key={save.id} save={save} />
                ))}
                {notStarted.map((n) => (
                    <Row key={n.id}>
                        <span className="text-destructive">The run did not start:</span>
                        <span className="min-w-0 truncate font-medium">{n.name}</span>
                        <span className="w-full break-words whitespace-pre-wrap">{n.problem}</span>
                        <Button
                            size="sm"
                            variant="ghost"
                            className="ml-auto"
                            aria-label={`Close: the run of ${n.name} did not start`}
                            onClick={() => forgetNotStarted(n.id)}
                        >
                            Close
                        </Button>
                    </Row>
                ))}
                {shownRuns.slice(0, SHOWN_MAX_COUNT).map((run) => (
                    <RunRow key={run.id} run={run} />
                ))}
                {more > 0 && (
                    <Row>
                        <Link className="underline underline-offset-2" href="/pipelines">
                            {more} more {more === 1 ? 'run' : 'runs'}
                        </Link>
                    </Row>
                )}
            </ul>
        </section>
    );
}
