import { useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import AppLayout from '@/layouts/AppLayout';
import { type AuditEvent, sampleEvents } from '@/samples/agentAudit';

// The reserved status colors: allowed = good, denied = critical, always with
// the word, never color alone.
const DECISION = {
    allowed: { label: 'Allowed', dot: 'bg-success' },
    denied: { label: 'Denied', dot: 'bg-destructive' },
} as const;

const FILTERS = ['all', 'allowed', 'denied'] as const;

function Decision({ value }: { value: AuditEvent['decision'] }) {
    return (
        <span className="inline-flex items-center gap-1.5 text-sm">
            <span aria-hidden="true" className={`size-2 rounded-full ${DECISION[value].dot}`} />
            {DECISION[value].label}
        </span>
    );
}

const time = (at: string) => at.slice(0, 16).replace('T', ' ');

export default function AgentAuditPage() {
    const [filter, setFilter] = useState<(typeof FILTERS)[number]>('all');
    const [chosen, setChosen] = useState<string | null>(null);
    const events = sampleEvents.filter((e) => filter === 'all' || e.decision === filter);
    const current = sampleEvents.find((e) => e.id === chosen);
    const count = (d: AuditEvent['decision']) => sampleEvents.filter((e) => e.decision === d).length;
    const agents = new Set(sampleEvents.map((e) => e.agent)).size;

    return (
        <AppLayout title="Agent audit">
            <p role="note" className="rounded-md border border-dashed px-3 py-2 text-sm text-muted-foreground">
                <Badge variant="outline">Sample data</Badge> No agent made these calls. The read-only MCP gateway and
                its audit log come in a later iteration; this page shows how its record could look.
            </p>
            <div className="grid grid-cols-3 gap-3">
                {[
                    ['Tool calls', sampleEvents.length],
                    ['Denied', count('denied')],
                    ['Agents', agents],
                ].map(([label, value]) => (
                    <Card key={label} size="sm">
                        <CardHeader>
                            <CardDescription>{label}</CardDescription>
                            <CardTitle className="text-xl tabular-nums">{value}</CardTitle>
                        </CardHeader>
                    </Card>
                ))}
            </div>
            <Card>
                <CardHeader>
                    <CardTitle>Tool calls</CardTitle>
                    <CardDescription>Newest first. Choose a call for its details.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                    <div role="group" aria-label="Decision" className="flex gap-1">
                        {FILTERS.map((f) => (
                            <Button
                                key={f}
                                size="sm"
                                variant={f === filter ? 'default' : 'outline'}
                                aria-pressed={f === filter}
                                onClick={() => setFilter(f)}
                                className="capitalize"
                            >
                                {f}
                            </Button>
                        ))}
                    </div>
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead>Time (UTC)</TableHead>
                                <TableHead className="hidden sm:table-cell">Agent</TableHead>
                                <TableHead>Tool</TableHead>
                                <TableHead>Decision</TableHead>
                                <TableHead className="hidden text-right md:table-cell">Rows</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {events.map((e) => (
                                <TableRow
                                    key={e.id}
                                    data-state={e.id === chosen ? 'selected' : undefined}
                                    className="cursor-pointer"
                                    onClick={() => setChosen(e.id)}
                                >
                                    <TableCell className="tabular-nums">
                                        <span className="hidden sm:inline">{time(e.at)}</span>
                                        <span className="sm:hidden">{time(e.at).slice('YYYY-'.length)}</span>
                                    </TableCell>
                                    <TableCell className="hidden sm:table-cell">{e.agent}</TableCell>
                                    <TableCell>
                                        <button
                                            type="button"
                                            className="font-mono text-xs underline-offset-4 hover:underline"
                                            onClick={() => setChosen(e.id)}
                                        >
                                            {e.tool}
                                        </button>
                                    </TableCell>
                                    <TableCell>
                                        <Decision value={e.decision} />
                                    </TableCell>
                                    <TableCell className="hidden text-right tabular-nums md:table-cell">
                                        {e.rows ?? '—'}
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </CardContent>
            </Card>
            {current && (
                <Card aria-live="polite">
                    <CardHeader>
                        <CardTitle className="font-mono text-base">{current.tool}</CardTitle>
                        <CardDescription>
                            {current.id} · {time(current.at)} UTC · {current.agent}
                        </CardDescription>
                    </CardHeader>
                    <CardContent>
                        <dl className="grid grid-cols-[7rem_1fr] gap-x-4 gap-y-2 text-sm">
                            <dt className="text-muted-foreground">Input</dt>
                            <dd className="break-words">{current.input}</dd>
                            <dt className="text-muted-foreground">Decision</dt>
                            <dd>
                                <Decision value={current.decision} />
                            </dd>
                            <dt className="text-muted-foreground">Reason</dt>
                            <dd>{current.reason}</dd>
                            <dt className="text-muted-foreground">Rows returned</dt>
                            <dd className="tabular-nums">{current.rows ?? 'none'}</dd>
                            <dt className="text-muted-foreground">Duration</dt>
                            <dd className="tabular-nums">{current.ms} ms</dd>
                        </dl>
                    </CardContent>
                </Card>
            )}
        </AppLayout>
    );
}
