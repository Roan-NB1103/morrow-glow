import { Link } from '@inertiajs/react';

import { Button } from '@/components/ui/button';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { ACTIVE, duration, type Run, shortId, StatusBadge, time, TRIGGER } from '@/lib/runs';

export default function RunTable({ runs, onCancel }: { runs: Run[]; onCancel: (id: string) => void }) {
    return (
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
                {runs.map((run) => (
                    <TableRow key={run.id} data-run={run.id}>
                        <TableCell>
                            <Link
                                href={`/pipelines/runs/${run.id}`}
                                className="font-medium underline-offset-2 hover:underline"
                            >
                                {run.model ?? run.pipeline.title ?? run.pipeline.name ?? 'Unknown pipeline'}
                            </Link>
                            <div className="text-xs text-muted-foreground">
                                Run ID{' '}
                                <code className="font-mono" title={run.id}>
                                    {shortId(run.id)}
                                </code>
                            </div>
                        </TableCell>
                        <TableCell>
                            <StatusBadge status={run.status} />
                        </TableCell>
                        <TableCell className="whitespace-nowrap">{time(run.created_at)}</TableCell>
                        <TableCell className="whitespace-nowrap tabular-nums">{duration(run)}</TableCell>
                        <TableCell className="text-right tabular-nums">
                            {run.steps_succeeded ?? '—'} / {run.steps_failed ?? '—'}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">{run.materializations ?? '—'}</TableCell>
                        <TableCell>
                            {TRIGGER[run.trigger]}
                            {run.retry_of !== null && (
                                <div className="text-xs text-muted-foreground">
                                    of run{' '}
                                    <code className="font-mono" title={run.retry_of}>
                                        {shortId(run.retry_of)}
                                    </code>
                                </div>
                            )}
                        </TableCell>
                        <TableCell className="text-right">
                            {run.status !== null && ACTIVE.includes(run.status) && run.status !== 'canceling' && (
                                <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() => onCancel(run.id)}
                                    aria-label={`Cancel run ${shortId(run.id)}`}
                                >
                                    Cancel
                                </Button>
                            )}
                        </TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    );
}
