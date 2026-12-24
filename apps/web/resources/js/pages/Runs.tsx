import { router, useForm, usePage } from '@inertiajs/react';
import { useEffect } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import AppLayout from '@/layouts/AppLayout';

// The Control Plane's runs API (GET /api/v1/runs).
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
type Trigger = 'manual' | 'command_line' | 'retry' | 'other';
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
type Flash = { kind: 'started' | 'cancel'; run: string } | { kind: 'error'; message: string };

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
    retry: 'Automatic retry',
    other: 'Other',
};

function time(value: string | null): string {
    if (value === null) return '—';
    return new Date(value).toLocaleString('en-GB', {
        dateStyle: 'medium',
        timeStyle: 'medium',
    });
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

export default function RunsPage({
    runs,
    error,
    source,
    next_key,
}: {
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

    const launch = () => form.post('/runs', { preserveScroll: true });
    const cancel = (id: string) => router.post(`/runs/${id}/cancel`, {}, { preserveScroll: true });

    return (
        <AppLayout
            title="Pipeline runs"
            actions={
                <>
                    <Button variant="outline" onClick={() => router.reload()}>
                        Reload
                    </Button>
                    <Button onClick={launch} disabled={form.processing || error !== null}>
                        {form.processing ? 'Starting…' : 'Refresh warehouse'}
                    </Button>
                </>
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
                    Warehouse refresh queued (run ID <code className="font-mono text-xs">{flash.run.slice(0, 8)}</code>
                    ). The orchestrator runs one at a time.
                </p>
            )}
            {flash?.kind === 'cancel' && (
                <p role="status" className="rounded-md border px-3 py-2 text-sm">
                    Stopping run ID <code className="font-mono text-xs">{flash.run.slice(0, 8)}</code> was requested.
                </p>
            )}
            <div className="grid gap-4 sm:grid-cols-3">
                <Card>
                    <CardHeader>
                        <CardDescription>Active runs</CardDescription>
                        <CardTitle className="text-2xl tabular-nums">{active.length}</CardTitle>
                    </CardHeader>
                </Card>
                <Card>
                    <CardHeader>
                        <CardDescription>Last run</CardDescription>
                        <CardTitle className="text-base">
                            {list[0] ? <StatusBadge status={list[0].status} /> : '—'}
                        </CardTitle>
                    </CardHeader>
                    <CardContent className="text-xs text-muted-foreground">
                        {list[0] ? time(list[0].created_at) : 'No run yet'}
                    </CardContent>
                </Card>
                <Card>
                    <CardHeader>
                        <CardDescription>What Warehouse refresh does</CardDescription>
                    </CardHeader>
                    <CardContent className="text-xs text-muted-foreground">
                        Builds Silver and Gold with dbt from the Bronze tables already loaded, and runs every dbt test
                        as a check. A failed run is retried up to twice, from the assets that failed. Loading Bronze is
                        a separate step (dlt) for now.
                    </CardContent>
                </Card>
            </div>
            <Card>
                <CardHeader>
                    <CardTitle>History</CardTitle>
                    <CardDescription>
                        The newest 25 runs of every pipeline, however they were started.
                        {active.length > 0 && ' Updating every 3 seconds.'}
                    </CardDescription>
                </CardHeader>
                <CardContent>
                    {list.length === 0 ? (
                        <p className="text-sm text-muted-foreground">
                            No run yet. Refresh warehouse starts the first one.
                        </p>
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
