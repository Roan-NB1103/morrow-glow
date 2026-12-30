import { Link } from '@inertiajs/react';
import { useEffect, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { cancelRun, markSeen } from '@/lib/activity';
import { ApiError, readRun } from '@/lib/editor';
import { ACTIVE, duration, type Run, StatusBadge } from '@/lib/runs';

export interface StartedRun {
    run: Run;
    /** Full name of the model whose table is shown afterwards; null for a pipeline run without one. */
    model: string | null;
    whole: boolean;
}

// The run list's rhythm; a model alone takes some ten seconds to build.
const POLL_MS = 2000;
const RETRY_MS = 5000;
const NOT_FOUND = 404;

// The run that the editor started: its state, read again until it is over.
export default function ModelRun({
    started,
    onSuccess,
    onShow,
    onDismiss,
}: {
    started: StartedRun;
    onSuccess: (model: string) => void;
    onShow: (model: string) => void;
    onDismiss: () => void;
}) {
    const [run, setRun] = useState(started.run);
    const [problem, setProblem] = useState<string | null>(null);
    const done = useRef(onSuccess);
    done.current = onSuccess;
    const { id } = started.run;
    const { model } = started;

    useEffect(() => {
        const abort = new AbortController();
        let timer = 0;
        const tick = async () => {
            try {
                const next = await readRun(id, abort.signal);
                setRun(next);
                setProblem(null);
                if (next.status !== null && !ACTIVE.includes(next.status)) markSeen(id);
                if (next.status === 'success' && model !== null) done.current(model);
                if (next.status === null || ACTIVE.includes(next.status)) timer = window.setTimeout(tick, POLL_MS);
            } catch (e) {
                if (abort.signal.aborted) return;
                setProblem((e as Error).message);
                // Asking again would bring the same answer.
                if (e instanceof ApiError && (e.code === 'signed_out' || e.status === NOT_FOUND)) return;
                timer = window.setTimeout(tick, RETRY_MS);
            }
        };
        void tick();
        return () => {
            abort.abort();
            window.clearTimeout(timer);
        };
    }, [id, model]);

    const active = run.status === null || ACTIVE.includes(run.status);
    const [asked, setAsked] = useState(false);
    const [notCanceled, setNotCanceled] = useState<string | null>(null);
    const cancel = async () => {
        setAsked(true);
        setNotCanceled(null);
        try {
            setRun(await cancelRun(id));
        } catch (e) {
            setNotCanceled((e as Error).message);
        } finally {
            setAsked(false);
        }
    };
    return (
        <section
            aria-label="Run"
            data-run={id}
            className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border bg-card px-4 py-3 text-sm"
        >
            <span className="font-medium">{started.whole ? 'Whole pipeline' : `Model ${model}`}</span>
            <span role="status">
                <StatusBadge status={run.status} />
            </span>
            <span className="text-muted-foreground tabular-nums">{duration(run)}</span>
            {problem !== null && <span className="text-muted-foreground">The state could not be read: {problem}</span>}
            {notCanceled !== null && <span className="text-destructive">Not canceled: {notCanceled}</span>}
            {run.status === 'failure' && (
                <span className="text-muted-foreground">The log says why the run failed.</span>
            )}
            <span className="ml-auto flex flex-wrap items-center gap-2">
                {run.status === 'success' && model !== null && (
                    <Button size="sm" variant="outline" onClick={() => onShow(model)}>
                        Show {model}
                    </Button>
                )}
                <Link className="underline underline-offset-2" href={`/pipelines/runs/${id}`}>
                    {active ? 'Watch the log' : 'Open the log'}
                </Link>
                {active && run.status !== 'canceling' && (
                    <Button size="sm" variant="outline" disabled={asked} onClick={() => void cancel()}>
                        Cancel
                    </Button>
                )}
                {!active && (
                    <Button size="sm" variant="ghost" onClick={onDismiss} aria-label="Close the run's state">
                        Close
                    </Button>
                )}
            </span>
        </section>
    );
}
