import { Link, router, useForm, usePage } from '@inertiajs/react';
import { useEffect } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import TableNames from '@/components/TableNames';
import RunTable from '@/components/RunTable';
import { Button, buttonVariants } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import AppLayout from '@/layouts/AppLayout';
import type { PipelineTables } from '@/lib/editor';
import { ACTIVE, type Run, shortId, StatusBadge, time, TRIGGER } from '@/lib/runs';

// The Control Plane's pipelines and runs APIs (GET /api/v1/pipelines, /api/v1/runs).
interface ProjectPipeline {
    custom: false;
    name: string;
    title: string;
    description: string;
    schedule: {
        name: string;
        cron: string;
        timezone: string | null;
        running: boolean;
        next_run_at: string | null;
    } | null;
}
/** A pipeline that a person made (ADR-0026). */
export interface OwnPipeline extends PipelineTables {
    custom: true;
    name: string;
    title: string;
    /** Every table that a run builds, in order. */
    builds: string[];
    /** Why it does not start. */
    problem: string | null;
}
type Flash =
    | { kind: 'started'; run: string; pipeline: string | null }
    | { kind: 'cancel'; run: string }
    | { kind: 'error'; message: string };

// The pipeline that people may start at once (POST /api/v1/runs).
const STARTABLE = 'retail_daily';
const POLL_MS = 3000;

// "M H * * *" reads as a daily time; anything else is shown as the cron expression.
function cadence(cron: string, timezone: string | null): string {
    const daily = /^(\d{1,2}) (\d{1,2}) \* \* \*$/.exec(cron);
    const zone = timezone ?? 'UTC';
    if (daily === null) return `Cron ${cron} (${zone})`;
    const [, minute, hour] = daily;
    return `Every day at ${hour.padStart(2, '0')}:${minute.padStart(2, '0')} ${zone}`; // HH:MM
}

export default function PipelinesPage({
    pipelines,
    runs,
    runs_shown,
    error,
    source,
    next_key,
}: {
    pipelines: { pipelines: (ProjectPipeline | OwnPipeline)[]; warning: string | null } | null;
    runs: { runs: Run[] } | null;
    runs_shown: number;
    error: string | null;
    source: string;
    next_key: string;
}) {
    const flash = (usePage().flash as { run?: Flash }).run;
    const list = runs?.runs ?? [];
    const active = list.filter((r) => r.status !== null && ACTIVE.includes(r.status));
    const form = useForm<{ idempotency_key: string; pipeline?: string }>({ idempotency_key: next_key });
    useEffect(() => form.setData('idempotency_key', next_key), [next_key]); // eslint-disable-line react-hooks/exhaustive-deps

    // Reload the runs while one is queued or running.
    useEffect(() => {
        if (active.length === 0) return;
        const timer = window.setTimeout(() => router.reload({ only: ['runs', 'error'] }), POLL_MS);
        return () => window.clearTimeout(timer);
    }, [runs]); // eslint-disable-line react-hooks/exhaustive-deps

    const start = (pipeline: string) => {
        form.transform(({ idempotency_key }) =>
            pipeline === STARTABLE ? { idempotency_key } : { idempotency_key, pipeline },
        );
        form.post('/runs', { preserveScroll: true });
    };
    const cancel = (id: string) => router.post(`/runs/${id}/cancel`, {}, { preserveScroll: true });

    return (
        <AppLayout
            title="Pipelines"
            actions={
                <span className="flex flex-wrap gap-2">
                    <Link href="/pipelines/new-pipeline" className={buttonVariants()}>
                        New pipeline
                    </Link>
                    <Button variant="outline" onClick={() => router.reload()}>
                        Reload
                    </Button>
                </span>
            }
        >
            <p className="text-xs text-muted-foreground">Source: {source}</p>
            {error !== null && <ControlPlaneError error={error} />}
            {pipelines?.warning != null && (
                <p role="status" className="rounded-md border border-warning/50 bg-warning/8 px-3 py-2 text-sm">
                    Your own pipelines are not listed: {pipelines.warning}
                </p>
            )}
            {flash?.kind === 'error' && (
                <p
                    role="alert"
                    className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
                >
                    {flash.message}
                </p>
            )}
            {flash?.kind === 'started' && (
                <p role="status" className="rounded-md border px-3 py-2 text-sm">
                    {flash.pipeline ?? 'The pipeline'} queued (run ID{' '}
                    <code className="font-mono text-xs">{shortId(flash.run)}</code>). The orchestrator runs one at a
                    time.{' '}
                    <Link className="underline" href={`/pipelines/runs/${flash.run}`}>
                        Watch its log
                    </Link>
                </p>
            )}
            {flash?.kind === 'cancel' && (
                <p role="status" className="rounded-md border px-3 py-2 text-sm">
                    Stopping run ID <code className="font-mono text-xs">{shortId(flash.run)}</code> was requested.
                </p>
            )}
            <div className="grid gap-4 lg:grid-cols-2">
                {(pipelines?.pipelines ?? []).map((pipeline) => {
                    const last = list.find((run) => run.model === null && run.pipeline.name === pipeline.name);
                    const busy = list.some(
                        (run) =>
                            run.model === null &&
                            run.pipeline.name === pipeline.name &&
                            run.status !== null &&
                            ACTIVE.includes(run.status),
                    );
                    return (
                        <Card key={pipeline.name} data-pipeline={pipeline.name}>
                            <CardHeader>
                                <CardTitle className="flex flex-wrap items-center gap-2">
                                    {pipeline.custom ? (
                                        <>
                                            <Link
                                                href={`/pipelines/${pipeline.name}`}
                                                className="font-mono underline-offset-2 hover:underline"
                                            >
                                                {pipeline.name}
                                            </Link>
                                            <span className="rounded border border-foreground/20 px-1 text-[0.6875rem] font-normal">
                                                yours
                                            </span>
                                        </>
                                    ) : (
                                        pipeline.title
                                    )}
                                </CardTitle>
                                <CardDescription className="break-words">
                                    {pipeline.custom ? (
                                        <>
                                            Brings up to date: <TableNames names={pipeline.tables} />
                                        </>
                                    ) : (
                                        pipeline.description
                                    )}
                                </CardDescription>
                            </CardHeader>
                            <CardContent className="grid gap-3 text-sm">
                                <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-1">
                                    <dt className="text-muted-foreground">Schedule</dt>
                                    {pipeline.custom ? (
                                        <dd className="text-xs leading-5 text-muted-foreground">Planned for v1.0.0</dd>
                                    ) : pipeline.schedule === null || pipeline.schedule.running ? (
                                        <dd>
                                            {pipeline.schedule === null
                                                ? 'None'
                                                : cadence(pipeline.schedule.cron, pipeline.schedule.timezone)}
                                        </dd>
                                    ) : (
                                        // Runs are started by hand until v1.0.0 (founder, 2026-12-30).
                                        <dd className="flex flex-wrap items-center gap-x-2 gap-y-1">
                                            <label className="flex items-center gap-2 text-muted-foreground opacity-60">
                                                <input type="checkbox" disabled checked={false} readOnly />
                                                {cadence(pipeline.schedule.cron, pipeline.schedule.timezone)}
                                            </label>
                                            <span className="text-xs text-muted-foreground">Planned for v1.0.0</span>
                                        </dd>
                                    )}
                                    <dt className="text-muted-foreground">Next run</dt>
                                    <dd>
                                        {!pipeline.custom && pipeline.schedule?.running
                                            ? time(pipeline.schedule.next_run_at)
                                            : 'When you start it'}
                                    </dd>
                                    <dt className="text-muted-foreground">Last run</dt>
                                    <dd className="flex flex-wrap items-center gap-2">
                                        {last === undefined ? (
                                            'None yet'
                                        ) : (
                                            <>
                                                <StatusBadge status={last.status} />
                                                <span className="text-muted-foreground">
                                                    {time(last.created_at)} · {TRIGGER[last.trigger]}
                                                </span>
                                            </>
                                        )}
                                    </dd>
                                </dl>
                                {pipeline.custom && pipeline.problem !== null && (
                                    <p className="break-words text-destructive">Does not start: {pipeline.problem}</p>
                                )}
                                {(pipeline.custom || pipeline.name === STARTABLE) && (
                                    <div className="flex flex-wrap items-center gap-3">
                                        <Button
                                            onClick={() => start(pipeline.name)}
                                            disabled={
                                                form.processing ||
                                                error !== null ||
                                                (pipeline.custom && pipeline.problem !== null)
                                            }
                                            aria-label={`Run ${pipeline.title} now`}
                                        >
                                            {form.processing ? 'Starting…' : 'Run now'}
                                        </Button>
                                        <span className="text-xs text-muted-foreground">
                                            {busy
                                                ? 'A run is in progress; a new one waits in the queue.'
                                                : 'A failed run is retried up to twice from the assets that failed.'}
                                        </span>
                                    </div>
                                )}
                            </CardContent>
                        </Card>
                    );
                })}
            </div>
            <Card>
                <CardHeader>
                    <CardTitle>Run history</CardTitle>
                    <CardDescription>
                        The newest {runs_shown} runs of every pipeline, however they were started.
                        {active.length > 0 && ' Updating every 3 seconds.'}
                    </CardDescription>
                </CardHeader>
                <CardContent>
                    {list.length === 0 ? (
                        <p className="text-sm text-muted-foreground">No run yet.</p>
                    ) : (
                        <RunTable runs={list} onCancel={cancel} />
                    )}
                </CardContent>
            </Card>
        </AppLayout>
    );
}
