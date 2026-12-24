import { router, useForm, usePage } from '@inertiajs/react';
import { useEffect } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import AppLayout from '@/layouts/AppLayout';

// The Control Plane's pipelines and runs APIs (GET /api/v1/pipelines, /api/v1/runs).
type Status =
    | 'queued'
    | 'not_started'
    | 'managed'
    | 'starting'
    | 'started'
    | 'suspended'
    | 'success'
    | 'failure'
    | 'canceling'
    | 'canceled';
type Trigger = 'manual' | 'command_line' | 'schedule' | 'retry' | 'other';
interface Run {
    id: string;
    pipeline: { name: string | null; title: string | null };
    trigger: Trigger;
    status: Status | null;
    created_at: string | null;
    started_at: string | null;
    ended_at: string | null;
    duration_seconds: number | null;
    launched_by: string | null;
    idempotency_key: string | null;
    retry_of: string | null;
    steps_succeeded: number | null;
    steps_failed: number | null;
    materializations: number | null;
}
interface Pipeline {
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
type Flash =
    | { kind: 'started'; run: string; pipeline: string | null }
    | { kind: 'cancel'; run: string }
    | { kind: 'error'; message: string };

// The pipeline that people may start at once (POST /api/v1/runs).
const STARTABLE = 'retail_daily';
const ACTIVE: Status[] = ['queued', 'not_started', 'starting', 'started', 'canceling'];
const POLL_MS = 3000;

// State colours are the reserved status colours, always with a text label.
const STATUS: Record<Status, { label: string; className: string }> = {
    queued: { label: 'Queued', className: 'border-neutral-300 text-neutral-700' },
    not_started: { label: 'Not started', className: 'border-neutral-300 text-neutral-700' },
    managed: { label: 'Managed', className: 'border-neutral-300 text-neutral-700' },
    starting: { label: 'Starting', className: 'border-sky-300 bg-sky-50 text-sky-800' },
    started: { label: 'Running', className: 'border-sky-300 bg-sky-50 text-sky-800' },
    suspended: { label: 'Suspended', className: 'border-amber-300 bg-amber-50 text-amber-900' },
    success: { label: 'Succeeded', className: 'border-green-300 bg-green-50 text-green-800' },
    failure: { label: 'Failed', className: 'border-red-300 bg-red-50 text-red-800' },
    canceling: { label: 'Canceling', className: 'border-amber-300 bg-amber-50 text-amber-900' },
    canceled: { label: 'Canceled', className: 'border-neutral-300 bg-neutral-100 text-neutral-700' },
};

function StatusBadge({ status }: { status: Status | null }) {
    const s = status === null ? undefined : STATUS[status];
    return (
        <Badge variant="outline" className={s?.className}>
            {ACTIVE.includes(status as Status) && (
                <span aria-hidden className="size-1.5 animate-pulse rounded-full bg-current" />
            )}
            {s?.label ?? 'Unknown'}
        </Badge>
    );
}

const TRIGGER: Record<Trigger, string> = {
    manual: 'Manual',
    command_line: 'Command line',
    schedule: 'Schedule',
    retry: 'Automatic retry',
    other: 'Other',
};

function time(value: string | null): string {
    if (value === null) return '—';
    return new Date(value).toLocaleString('en-GB', {
        dateStyle: 'medium',
        timeStyle: 'short',
    });
}

// "M H * * *" reads as a daily time; anything else is shown as the cron expression.
function cadence(cron: string, timezone: string | null): string {
    const daily = /^(\d{1,2}) (\d{1,2}) \* \* \*$/.exec(cron);
    const zone = timezone ?? 'UTC';
    if (daily === null) return `Cron ${cron} (${zone})`;
    const [, minute, hour] = daily;
    return `Every day at ${hour.padStart(2, '0')}:${minute.padStart(2, '0')} ${zone}`;
}

function duration(run: Run): string {
    const seconds =
        run.duration_seconds ??
        (run.started_at !== null && run.ended_at === null
            ? (Date.now() - new Date(run.started_at).getTime()) / 1000
            : null);
    if (seconds === null) return '—';
    const m = Math.floor(seconds / 60);
    const s = Math.round(seconds % 60);
    return m > 0 ? `${m} min ${s} s` : `${s} s`;
}

export default function PipelinesPage({
    pipelines,
    runs,
    error,
    source,
    next_key,
}: {
    pipelines: { pipelines: Pipeline[] } | null;
    runs: { runs: Run[] } | null;
    error: string | null;
    source: string;
    next_key: string;
}) {
    const flash = (usePage().flash as { run?: Flash }).run;
    const list = runs?.runs ?? [];
    const active = list.filter((r) => r.status !== null && ACTIVE.includes(r.status));
    const form = useForm({ idempotency_key: next_key });
    useEffect(() => form.setData('idempotency_key', next_key), [next_key]); // eslint-disable-line react-hooks/exhaustive-deps

    // Reload the runs while one is queued or running.
    useEffect(() => {
        if (active.length === 0) return;
        const timer = window.setTimeout(() => router.reload({ only: ['runs', 'error'] }), POLL_MS);
        return () => window.clearTimeout(timer);
    }, [runs]); // eslint-disable-line react-hooks/exhaustive-deps

    const start = () => form.post('/runs', { preserveScroll: true });
    const cancel = (id: string) => router.post(`/runs/${id}/cancel`, {}, { preserveScroll: true });

    return (
        <AppLayout
            title="Pipelines"
            actions={
                <Button variant="outline" onClick={() => router.reload()}>
                    Reload
                </Button>
            }
        >
            <p className="text-xs text-muted-foreground">Source: {source}</p>
            {error !== null && <ControlPlaneError error={error} />}
            {flash?.kind === 'error' && (
                <p role="alert" className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800">
                    {flash.message}
                </p>
            )}
            {flash?.kind === 'started' && (
                <p role="status" className="rounded-md border px-3 py-2 text-sm">
                    {flash.pipeline ?? 'The pipeline'} queued (run ID{' '}
                    <code className="font-mono text-xs">{flash.run.slice(0, 8)}</code>). The orchestrator runs one at a
                    time.
                </p>
            )}
            {flash?.kind === 'cancel' && (
                <p role="status" className="rounded-md border px-3 py-2 text-sm">
                    Stopping run ID <code className="font-mono text-xs">{flash.run.slice(0, 8)}</code> was requested.
                </p>
            )}
            <div className="grid gap-4 lg:grid-cols-2">
                {(pipelines?.pipelines ?? []).map((pipeline) => {
                    const last = list.find((run) => run.pipeline.name === pipeline.name);
                    const busy = list.some(
                        (run) =>
                            run.pipeline.name === pipeline.name && run.status !== null && ACTIVE.includes(run.status),
                    );
                    return (
                        <Card key={pipeline.name} data-pipeline={pipeline.name}>
                            <CardHeader>
                                <CardTitle>{pipeline.title}</CardTitle>
                                <CardDescription>{pipeline.description}</CardDescription>
                            </CardHeader>
                            <CardContent className="grid gap-3 text-sm">
                                <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-1">
                                    <dt className="text-muted-foreground">Schedule</dt>
                                    <dd>
                                        {pipeline.schedule === null
                                            ? 'None'
                                            : cadence(pipeline.schedule.cron, pipeline.schedule.timezone)}
                                        {pipeline.schedule !== null && !pipeline.schedule.running && ' (paused)'}
                                    </dd>
                                    <dt className="text-muted-foreground">Next run</dt>
                                    <dd>{time(pipeline.schedule?.next_run_at ?? null)}</dd>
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
                                {pipeline.name === STARTABLE && (
                                    <div className="flex flex-wrap items-center gap-3">
                                        <Button
                                            onClick={start}
                                            disabled={form.processing || error !== null}
                                            aria-label={`Run ${pipeline.title} now`}
                                        >
                                            {form.processing ? 'Starting…' : 'Run now'}
                                        </Button>
                                        <span className="text-xs text-muted-foreground">
                                            {busy
                                                ? 'A run is in progress; a new one waits in the queue.'
                                                : 'For a change that should not wait for the schedule. A failed run is retried up to twice from the assets that failed.'}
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
                        The newest 25 runs of every pipeline, however they were started.
                        {active.length > 0 && ' Updating every 3 seconds.'}
                    </CardDescription>
                </CardHeader>
                <CardContent>
                    {list.length === 0 ? (
                        <p className="text-sm text-muted-foreground">No run yet.</p>
                    ) : (
                        <Table>
                            <TableHeader>
                                <TableRow>
                                    <TableHead>Pipeline</TableHead>
                                    <TableHead>Status</TableHead>
                                    <TableHead>Created</TableHead>
                                    <TableHead>Duration</TableHead>
                                    <TableHead className="text-right">Steps ok / failed</TableHead>
                                    <TableHead className="text-right">Materializations</TableHead>
                                    <TableHead>Trigger</TableHead>
                                    <TableHead>
                                        <span className="sr-only">Actions</span>
                                    </TableHead>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {list.map((run) => (
                                    <TableRow key={run.id} data-run={run.id}>
                                        <TableCell>
                                            <div className="font-medium">
                                                {run.pipeline.title ?? run.pipeline.name ?? 'Unknown pipeline'}
                                            </div>
                                            <div className="text-xs text-muted-foreground">
                                                Run ID{' '}
                                                <code className="font-mono" title={run.id}>
                                                    {run.id.slice(0, 8)}
                                                </code>
                                            </div>
                                        </TableCell>
                                        <TableCell>
                                            <StatusBadge status={run.status} />
                                        </TableCell>
                                        <TableCell className="whitespace-nowrap">{time(run.created_at)}</TableCell>
                                        <TableCell className="whitespace-nowrap tabular-nums">
                                            {duration(run)}
                                        </TableCell>
                                        <TableCell className="text-right tabular-nums">
                                            {run.steps_succeeded ?? '—'} / {run.steps_failed ?? '—'}
                                        </TableCell>
                                        <TableCell className="text-right tabular-nums">
                                            {run.materializations ?? '—'}
                                        </TableCell>
                                        <TableCell>
                                            {TRIGGER[run.trigger]}
                                            {run.retry_of !== null && (
                                                <div className="text-xs text-muted-foreground">
                                                    of run{' '}
                                                    <code className="font-mono" title={run.retry_of}>
                                                        {run.retry_of.slice(0, 8)}
                                                    </code>
                                                </div>
                                            )}
                                        </TableCell>
                                        <TableCell className="text-right">
                                            {run.status !== null &&
                                                ACTIVE.includes(run.status) &&
                                                run.status !== 'canceling' && (
                                                    <Button
                                                        size="sm"
                                                        variant="outline"
                                                        onClick={() => cancel(run.id)}
                                                        aria-label={`Cancel run ${run.id.slice(0, 8)}`}
                                                    >
                                                        Cancel
                                                    </Button>
                                                )}
                                        </TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    )}
                </CardContent>
            </Card>
        </AppLayout>
    );
}
