import { Link, router } from '@inertiajs/react';
import { useEffect, useRef, useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import Modal from '@/components/Modal';
import PipelineForm from '@/components/PipelineForm';
import RunTable from '@/components/RunTable';
import TableNames from '@/components/TableNames';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import Waiting from '@/components/Waiting';
import AppLayout from '@/layouts/AppLayout';
import { cancelRun, isActive, reportNotStarted, start } from '@/lib/activity';
import { deletePipeline, type Table } from '@/lib/editor';
import type { Run } from '@/lib/runs';
import type { OwnPipeline } from '@/pages/Pipelines';

const POLL_MS = 3000; // as the list of pipelines
const RUNS = { only: ['runs', 'error'] };

// One pipeline that a person made: what a run builds, its runs, and the form to change it.
export default function PipelinePage({
    pipeline_name: name,
    pipeline,
    runs,
    runs_shown,
    tables,
    tables_error,
    error,
}: {
    pipeline_name: string;
    /** null when the Control Plane could not say. */
    pipeline: OwnPipeline | null;
    runs: { runs: Run[] } | null;
    runs_shown: number;
    tables: { tables: Table[] } | null;
    tables_error: string | null;
    error: string | null;
}) {
    const list = runs?.runs ?? [];
    const active = list.some(isActive);
    const [editing, setEditing] = useState(false);
    const [deleting, setDeleting] = useState(false);
    const [busy, setBusy] = useState<'start' | 'delete' | null>(null);
    const [problem, setProblem] = useState<string | null>(null);
    // A second press after a lost answer finds the run of the first one.
    const key = useRef<string | null>(null);

    useEffect(() => {
        if (!active) return;
        const timer = window.setTimeout(() => router.reload(RUNS), POLL_MS);
        return () => window.clearTimeout(timer);
    }, [runs]); // eslint-disable-line react-hooks/exhaustive-deps

    // An answer that comes after the page was left changes nothing on the next one.
    const here = useRef(true);
    useEffect(() => {
        here.current = true;
        return () => {
            here.current = false;
        };
    }, []);
    const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e));

    const run = async () => {
        setBusy('start');
        setProblem(null);
        key.current ??= crypto.randomUUID();
        try {
            await start(key.current, { pipeline: name });
            key.current = null;
            if (here.current) router.reload(RUNS);
        } catch (e) {
            if (!here.current) return reportNotStarted(name, messageOf(e));
            setProblem(`Not started: ${messageOf(e)}`);
        } finally {
            setBusy(null);
        }
    };
    const remove = async () => {
        setBusy('delete');
        setProblem(null);
        try {
            await deletePipeline(name);
            if (here.current) router.visit('/pipelines');
        } catch (e) {
            setDeleting(false);
            setProblem(`Not deleted: ${messageOf(e)}`);
        } finally {
            setBusy(null);
        }
    };
    const cancel = async (id: string) => {
        setProblem(null);
        try {
            const run = await cancelRun(id);
            if (isActive(run) && run.status !== 'canceling') setProblem('The run goes on. Try again.');
        } catch (e) {
            setProblem(`Not canceled: ${messageOf(e)}`);
        }
        if (here.current) router.reload(RUNS);
    };

    return (
        <AppLayout
            title={name}
            actions={
                pipeline !== null && !editing ? (
                    <span className="flex flex-wrap gap-2">
                        <Button
                            onClick={() => void run()}
                            disabled={busy !== null || pipeline.problem !== null}
                            aria-label={`Run ${name} now`}
                        >
                            {busy === 'start' ? 'Starting…' : 'Run now'}
                        </Button>
                        <Button variant="outline" disabled={busy !== null} onClick={() => setEditing(true)}>
                            Edit
                        </Button>
                        <Button variant="outline" disabled={busy !== null} onClick={() => setDeleting(true)}>
                            Delete
                        </Button>
                    </span>
                ) : undefined
            }
        >
            <p className="text-sm">
                <Link href="/pipelines" className="underline underline-offset-2">
                    All pipelines
                </Link>
            </p>
            {error !== null && <ControlPlaneError error={error} />}
            {problem !== null && (
                <p role="alert" className="text-sm break-words whitespace-pre-wrap text-destructive">
                    {problem}
                </p>
            )}
            {busy === 'start' && <Waiting reason="start" />}
            {pipeline?.problem != null && (
                <p role="alert" className="rounded-md border border-destructive/50 px-3 py-2 text-sm break-words">
                    This pipeline does not start: {pipeline.problem}
                </p>
            )}
            {pipeline !== null && editing && tables_error !== null && <ControlPlaneError error={tables_error} />}
            {pipeline !== null && editing && tables !== null && (
                <PipelineForm
                    name={name}
                    tables={tables.tables}
                    start={pipeline}
                    onSaved={() => {
                        setEditing(false);
                        router.reload();
                    }}
                    onCancel={() => setEditing(false)}
                />
            )}
            {pipeline !== null && !editing && (
                <Card>
                    <CardHeader>
                        <CardTitle>What a run does</CardTitle>
                        <CardDescription>The steps are worked out again at each run.</CardDescription>
                    </CardHeader>
                    <CardContent>
                        <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-2 text-sm">
                            <dt className="text-muted-foreground">Brings up to date</dt>
                            <dd className="break-words">
                                <TableNames names={pipeline.tables} />
                            </dd>
                            <dt className="text-muted-foreground">New data</dt>
                            <dd>
                                {pipeline.load_new_data
                                    ? 'Loads all bronze tables first'
                                    : 'Not loaded: uses the data that is there'}
                            </dd>
                            <dt className="text-muted-foreground">Tables they read</dt>
                            <dd>{pipeline.include_upstream ? 'Built too' : 'Used as they are'}</dd>
                            <dt className="text-muted-foreground">Builds, in order</dt>
                            <dd className="break-words">
                                {pipeline.builds.length === 0 ? '—' : <TableNames names={pipeline.builds} />}
                            </dd>
                            <dt className="text-muted-foreground">Schedule</dt>
                            <dd className="text-muted-foreground">Planned for v1.0.0</dd>
                        </dl>
                    </CardContent>
                </Card>
            )}
            <Card>
                <CardHeader>
                    <CardTitle>Run history</CardTitle>
                    <CardDescription>
                        The newest {runs_shown} runs of this pipeline. One run goes at a time; the next waits in the
                        queue.
                    </CardDescription>
                </CardHeader>
                <CardContent>
                    {list.length === 0 ? (
                        <p className="text-sm text-muted-foreground">No run yet.</p>
                    ) : (
                        <RunTable runs={list} onCancel={(id) => void cancel(id)} />
                    )}
                </CardContent>
            </Card>
            <Modal
                open={deleting}
                title={`Delete the pipeline ${name}?`}
                description="Its tables stay, and the retail daily load still builds them."
                onClose={() => busy !== 'delete' && setDeleting(false)}
            >
                {busy === 'delete' && <Waiting reason="pipeline" />}
                <div className="flex justify-end gap-2">
                    <Button variant="outline" size="lg" disabled={busy !== null} onClick={() => setDeleting(false)}>
                        Cancel
                    </Button>
                    <Button variant="destructive" size="lg" disabled={busy !== null} onClick={() => void remove()}>
                        {busy === 'delete' ? 'Deleting…' : 'Delete pipeline'}
                    </Button>
                </div>
            </Modal>
        </AppLayout>
    );
}
