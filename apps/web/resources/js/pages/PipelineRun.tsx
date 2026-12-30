import { Link, router, usePage } from '@inertiajs/react';
import { useCallback, useEffect, useRef, useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import LogViewer, { type LogLine, MAX_LINES } from '@/components/LogViewer';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import AppLayout from '@/layouts/AppLayout';
import { markSeen } from '@/lib/activity';
import { plain } from '@/lib/ansi';
import { ACTIVE, duration, type Run, shortId, type Status, StatusBadge, time, TRIGGER } from '@/lib/runs';
import { cn } from '@/lib/utils';

// The Control Plane's run log APIs, through this app's JSON routes
// (GET /pipelines/runs/{id}/events and /output).
interface RunEvent {
    time: string | null;
    level: string | null;
    kind: string | null;
    step: string | null;
    message: string;
    error: string | null;
    file: string | null;
}
interface EventsPage {
    status: Status | null;
    events: RunEvent[];
    cursor: string;
    has_more: boolean;
}
interface OutputPage {
    file: string;
    stdout: string;
    stderr: string;
    cursor: string | null;
}
interface Output {
    stdout: string;
    stderr: string;
    cursor: string | null;
    trimmed: boolean;
}

// While the run is active the page asks for new lines every second.
const POLL_MS = 1000;
const RETRY_MS = 5000;
// Each stream keeps its newest 2 MiB on the page.
const MAX_CHARS = 2 << 20;

async function getJson<T>(url: string, signal: AbortSignal): Promise<T> {
    const response = await fetch(url, { headers: { Accept: 'application/json' }, signal, credentials: 'same-origin' });
    const body = await response.json().catch(() => null);
    if (!response.ok) throw new Error(body?.error ?? `The server answered ${response.status}.`);
    return body as T;
}

function keepTail(text: string): [string, boolean] {
    return text.length > MAX_CHARS ? [text.slice(text.length - MAX_CHARS), true] : [text, false];
}

export default function PipelineRunPage({
    id,
    run,
    error,
    source,
}: {
    id: string;
    run: Run | null;
    error: string | null;
    source: string;
}) {
    const flash = (usePage().flash as { run?: { kind: string; message?: string } }).run;
    const [tab, setTab] = useState<'events' | 'output'>('events');
    const [events, setEvents] = useState<LogLine[]>([]);
    const [eventsTrimmed, setEventsTrimmed] = useState(false);
    const [status, setStatus] = useState<Status | null>(run?.status ?? null);
    const [files, setFiles] = useState<{ key: string; steps: string[] }[]>([]);
    const [file, setFile] = useState<string | null>(null);
    const [stream, setStream] = useState<'stdout' | 'stderr'>('stdout');
    const [outputs, setOutputs] = useState<Record<string, Output>>({});
    const [logError, setLogError] = useState<string | null>(null);
    const counter = useRef(0);
    const active = status !== null && ACTIVE.includes(status);
    const activeRef = useRef(active);
    activeRef.current = active;
    // Whoever sees the end here needs no badge for it on the next page.
    useEffect(() => {
        if (status !== null && !ACTIVE.includes(status)) markSeen(id);
    }, [id, status]);

    // Events: from the start, then after the last cursor, until the run is over.
    useEffect(() => {
        const abort = new AbortController();
        let timer = 0;
        let cursor: string | null = null;
        let finalSeen = false;
        const tick = async () => {
            try {
                const params = new URLSearchParams({ limit: '500' });
                if (cursor !== null) params.set('after', cursor);
                const page = await getJson<EventsPage>(`/pipelines/runs/${id}/events?${params}`, abort.signal);
                cursor = page.cursor;
                setLogError(null);
                if (page.events.length > 0) {
                    const lines = page.events.map((e) => ({
                        key: String(counter.current++),
                        time: e.time,
                        level: e.level,
                        step: e.step,
                        text: e.error === null ? e.message : `${e.message}\n${e.error}`,
                    }));
                    setEvents((old) => {
                        const all = old.concat(lines);
                        if (all.length <= MAX_LINES) return all;
                        setEventsTrimmed(true);
                        return all.slice(all.length - MAX_LINES);
                    });
                    const captured = page.events.filter((e) => e.kind === 'logs_captured' && e.file !== null);
                    if (captured.length > 0) {
                        setFiles((old) => {
                            const known = new Set(old.map((f) => f.key));
                            const added = captured
                                .filter((e) => !known.has(e.file as string))
                                .map((e) => ({ key: e.file as string, steps: e.step ? [e.step] : [] }));
                            return added.length === 0 ? old : old.concat(added);
                        });
                        setFile((current) => current ?? (captured[0].file as string));
                    }
                }
                setStatus(page.status);
                const over = page.status !== null && !ACTIVE.includes(page.status);
                if (over && !finalSeen) {
                    finalSeen = true;
                    router.reload({ only: ['run', 'error'] });
                }
                if (page.has_more) timer = window.setTimeout(tick, 0);
                else if (!over) timer = window.setTimeout(tick, POLL_MS);
            } catch (e) {
                if (abort.signal.aborted) return;
                setLogError((e as Error).message);
                timer = window.setTimeout(tick, RETRY_MS);
            }
        };
        void tick();
        return () => {
            abort.abort();
            window.clearTimeout(timer);
        };
    }, [id]);

    // Raw output of the chosen file: after its cursor, while the run is
    // active, and once more after it ends, until nothing new comes.
    useEffect(() => {
        if (file === null) return;
        const abort = new AbortController();
        let timer = 0;
        const tick = async (cursor: string | null) => {
            try {
                const params = new URLSearchParams({ file });
                if (cursor !== null) params.set('cursor', cursor);
                const page = await getJson<OutputPage>(`/pipelines/runs/${id}/output?${params}`, abort.signal);
                const fresh = page.stdout.length > 0 || page.stderr.length > 0;
                setOutputs((old) => {
                    const before = old[file] ?? { stdout: '', stderr: '', cursor: null, trimmed: false };
                    const [stdout, t1] = keepTail(before.stdout + page.stdout);
                    const [stderr, t2] = keepTail(before.stderr + page.stderr);
                    return {
                        ...old,
                        [file]: { stdout, stderr, cursor: page.cursor, trimmed: before.trimmed || t1 || t2 },
                    };
                });
                if (fresh) timer = window.setTimeout(() => tick(page.cursor), activeRef.current ? POLL_MS : 0);
                else if (activeRef.current) timer = window.setTimeout(() => tick(page.cursor), POLL_MS);
            } catch (e) {
                if (abort.signal.aborted) return;
                setLogError((e as Error).message);
                timer = window.setTimeout(() => tick(cursor), RETRY_MS);
            }
        };
        void tick(outputs[file]?.cursor ?? null);
        return () => {
            abort.abort();
            window.clearTimeout(timer);
        };
    }, [id, file, active]); // eslint-disable-line react-hooks/exhaustive-deps

    const output = file === null ? undefined : outputs[file];
    const outputLines: LogLine[] = (output?.[stream] ?? '')
        .split('\n')
        .map((text, i) => ({ key: String(i), text }))
        .filter((line, i, all) => !(i === all.length - 1 && line.text === ''));
    const eventsText = useCallback(
        () =>
            events
                .map((l) => `${l.time ?? ''} ${(l.level ?? '').toUpperCase()} ${l.step ?? ''} ${plain(l.text)}`)
                .join('\n') + '\n',
        [events],
    );
    const short = shortId(id);
    const title = run?.model ?? run?.pipeline.title ?? run?.pipeline.name ?? 'Run';

    return (
        <AppLayout
            title={`${title} · run ${short}`}
            shownRun={id}
            actions={
                <div className="flex gap-2">
                    {active && status !== 'canceling' && (
                        <Button
                            variant="outline"
                            onClick={() => router.post(`/pipelines/runs/${id}/cancel`, {}, { preserveScroll: true })}
                            aria-label={`Cancel run ${short}`}
                        >
                            Cancel run
                        </Button>
                    )}
                    <Link
                        href="/pipelines"
                        className="inline-flex h-9 items-center rounded-md border px-3 text-sm font-medium hover:bg-accent"
                    >
                        All pipelines
                    </Link>
                </div>
            }
        >
            <p className="text-xs text-muted-foreground">Source: {source}</p>
            {error !== null && <ControlPlaneError error={error} />}
            {flash?.kind === 'error' && (
                <p
                    role="alert"
                    className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
                >
                    {flash.message}
                </p>
            )}
            {flash?.kind === 'cancel' && (
                <p role="status" className="rounded-md border px-3 py-2 text-sm">
                    Stopping this run was requested.
                </p>
            )}
            {run !== null && (
                <Card>
                    <CardContent className="pt-6">
                        <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3 lg:grid-cols-6">
                            <div>
                                <dt className="text-muted-foreground">Status</dt>
                                <dd className="mt-1">
                                    <StatusBadge status={status ?? run.status} />
                                </dd>
                            </div>
                            <div>
                                <dt className="text-muted-foreground">Created</dt>
                                <dd className="mt-1 whitespace-nowrap">{time(run.created_at)}</dd>
                            </div>
                            <div>
                                <dt className="text-muted-foreground">Duration</dt>
                                <dd className="mt-1 tabular-nums">{duration(run)}</dd>
                            </div>
                            <div>
                                <dt className="text-muted-foreground">Steps ok / failed</dt>
                                <dd className="mt-1 tabular-nums">
                                    {run.steps_succeeded ?? '—'} / {run.steps_failed ?? '—'}
                                </dd>
                            </div>
                            <div>
                                <dt className="text-muted-foreground">Materializations</dt>
                                <dd className="mt-1 tabular-nums">{run.materializations ?? '—'}</dd>
                            </div>
                            <div>
                                <dt className="text-muted-foreground">Trigger</dt>
                                <dd className="mt-1">
                                    {TRIGGER[run.trigger]}
                                    {run.retry_of !== null && (
                                        <>
                                            {' of '}
                                            <Link className="underline" href={`/pipelines/runs/${run.retry_of}`}>
                                                run {shortId(run.retry_of)}
                                            </Link>
                                        </>
                                    )}
                                </dd>
                            </div>
                        </dl>
                    </CardContent>
                </Card>
            )}
            <Card>
                <CardHeader>
                    <CardTitle>Log</CardTitle>
                    <CardDescription>
                        {active
                            ? 'The run is in progress: new lines appear as the orchestrator records them.'
                            : 'The log of a finished run, as the orchestrator recorded it.'}
                    </CardDescription>
                </CardHeader>
                <CardContent className="grid gap-3">
                    {logError !== null && (
                        <p
                            role="alert"
                            className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
                        >
                            The log could not be read: {logError} Trying again.
                        </p>
                    )}
                    <div role="tablist" aria-label="Log view" className="flex gap-1 border-b">
                        {(
                            [
                                ['events', 'Events'],
                                ['output', 'Raw output'],
                            ] as const
                        ).map(([key, label]) => (
                            <button
                                key={key}
                                role="tab"
                                aria-selected={tab === key}
                                onClick={() => setTab(key)}
                                className={cn(
                                    '-mb-px border-b-2 px-3 py-1.5 text-sm',
                                    tab === key
                                        ? 'border-foreground font-medium'
                                        : 'border-transparent text-muted-foreground',
                                )}
                            >
                                {label}
                            </button>
                        ))}
                    </div>
                    {tab === 'events' ? (
                        <LogViewer
                            label="Run events"
                            lines={events}
                            live={active}
                            trimmed={eventsTrimmed}
                            levels
                            download={{ name: `run-${short}-events.log`, text: eventsText }}
                            empty="No event yet."
                        />
                    ) : (
                        <>
                            <div className="flex flex-wrap items-center gap-2 text-sm">
                                <select
                                    value={file ?? ''}
                                    onChange={(e) => setFile(e.target.value)}
                                    aria-label="Captured output"
                                    disabled={files.length === 0}
                                    className="h-8 rounded-md border bg-background px-2"
                                >
                                    {files.length === 0 && <option value="">No output captured yet</option>}
                                    {files.map((f) => (
                                        <option key={f.key} value={f.key}>
                                            {f.steps.length > 0 ? f.steps.join(', ') : f.key}
                                        </option>
                                    ))}
                                </select>
                                <div role="radiogroup" aria-label="Stream" className="flex gap-1">
                                    {(['stdout', 'stderr'] as const).map((s) => (
                                        <Button
                                            key={s}
                                            size="sm"
                                            role="radio"
                                            aria-checked={stream === s}
                                            variant={stream === s ? 'default' : 'outline'}
                                            onClick={() => setStream(s)}
                                        >
                                            {s}
                                        </Button>
                                    ))}
                                </div>
                            </div>
                            <LogViewer
                                label={`Raw output, ${stream}`}
                                lines={outputLines}
                                live={active}
                                trimmed={output?.trimmed ?? false}
                                download={{
                                    name: `run-${short}-${file ?? 'output'}-${stream}.log`,
                                    text: () => plain(output?.[stream] ?? ''),
                                }}
                                empty={
                                    files.length === 0
                                        ? 'No step has started writing output yet.'
                                        : `Nothing on ${stream} yet.`
                                }
                            />
                        </>
                    )}
                </CardContent>
            </Card>
        </AppLayout>
    );
}
