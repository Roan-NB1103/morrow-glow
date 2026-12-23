import { router } from '@inertiajs/react';
import { useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import MetricChart from '@/components/MetricChart';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import AppLayout from '@/layouts/AppLayout';

// The Control Plane's GET /api/v1/metrics.
interface Definition {
    name: string;
    label: string;
    unit: 'currency' | 'count';
    definition: string;
    grain: string;
    status: 'proposed' | 'approved';
}
type Row = { currency: string; grain: string; order_date_local: string | null } & Record<
    string,
    string | number | null
>;
interface Metrics {
    definitions: Definition[];
    source: { kind: string; description: string; through_batch: string } | null;
    daily: Row[];
    totals: Row[];
    truncated: boolean;
    problems: string[];
}

function format(value: unknown, unit: Definition['unit'], currency: string): string {
    const n = Number(value);
    if (!Number.isFinite(n)) return '—';
    return unit === 'currency'
        ? n.toLocaleString('en-US', { style: 'currency', currency, minimumFractionDigits: 2 })
        : n.toLocaleString('en-US');
}

export default function MetricsPage({
    metrics,
    error,
    source,
}: {
    metrics: Metrics | null;
    error: string | null;
    source: string;
}) {
    const definitions = metrics?.definitions ?? [];
    const [chosen, setChosen] = useState(definitions[0]?.name ?? 'total_revenue');
    const definition = definitions.find((d) => d.name === chosen) ?? definitions[0];
    const currencies = [...new Set((metrics?.totals ?? []).map((t) => t.currency))];
    const [currency, setCurrency] = useState(currencies[0] ?? 'USD');
    const daily = (metrics?.daily ?? []).filter((r) => r.currency === currency);
    const total = (metrics?.totals ?? []).find((t) => t.currency === currency);
    const series = daily.map((r) => ({ date: r.order_date_local ?? '', value: Number(r[chosen]) }));

    return (
        <AppLayout
            title="Metrics"
            actions={
                <Button variant="outline" onClick={() => router.reload()}>
                    Refresh
                </Button>
            }
        >
            <p className="text-xs text-muted-foreground">Source: {source}</p>
            {error !== null && <ControlPlaneError error={error} />}
            {metrics !== null && (
                <>
                    {metrics.source ? (
                        <p className="rounded-md border border-dashed px-3 py-2 text-sm text-muted-foreground">
                            <Badge variant="outline">Recorded result</Badge> The values are the recorded result of the
                            metric golden query on the synthetic demo data, through batch {metrics.source.through_batch}
                            . The metric layer will compute them later.
                        </p>
                    ) : (
                        <p className="text-sm text-muted-foreground">
                            No metric values are configured; only the definitions are shown.
                        </p>
                    )}
                    {metrics.problems.map((problem) => (
                        <p key={problem} role="alert" className="text-sm text-destructive">
                            {problem}
                        </p>
                    ))}
                    {currencies.length > 1 && (
                        <div role="group" aria-label="Currency" className="flex gap-1">
                            {currencies.map((c) => (
                                <Button
                                    key={c}
                                    size="sm"
                                    variant={c === currency ? 'default' : 'outline'}
                                    aria-pressed={c === currency}
                                    onClick={() => setCurrency(c)}
                                >
                                    {c}
                                </Button>
                            ))}
                        </div>
                    )}
                    {total && (
                        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                            {definitions
                                .filter((d) => d.name !== 'gross_revenue')
                                .map((d) => (
                                    <Card key={d.name} size="sm">
                                        <CardHeader>
                                            <CardDescription>{d.label}, all days</CardDescription>
                                            <CardTitle className="text-xl tabular-nums">
                                                {format(total[d.name], d.unit, currency)}
                                            </CardTitle>
                                        </CardHeader>
                                    </Card>
                                ))}
                        </div>
                    )}
                    {series.length > 0 && definition && (
                        <Card>
                            <CardHeader>
                                <CardTitle>{definition.label} per day</CardTitle>
                                <CardDescription>
                                    {currency}, by {definition.grain}
                                    {metrics.truncated && '; only the first 1000 days are shown'}. The first and last
                                    days hold only part of a day's orders.
                                </CardDescription>
                            </CardHeader>
                            <CardContent className="space-y-3">
                                <div role="group" aria-label="Metric" className="flex flex-wrap gap-1">
                                    {definitions.map((d) => (
                                        <Button
                                            key={d.name}
                                            size="sm"
                                            variant={d.name === chosen ? 'default' : 'outline'}
                                            aria-pressed={d.name === chosen}
                                            onClick={() => setChosen(d.name)}
                                        >
                                            {d.label}
                                        </Button>
                                    ))}
                                </div>
                                <MetricChart rows={series} label={definition.label} />
                                <details>
                                    <summary className="cursor-pointer text-sm text-muted-foreground">
                                        Show as table
                                    </summary>
                                    <Table>
                                        <TableHeader>
                                            <TableRow>
                                                <TableHead>Order date</TableHead>
                                                <TableHead className="text-right">{definition.label}</TableHead>
                                            </TableRow>
                                        </TableHeader>
                                        <TableBody>
                                            {daily.map((r) => (
                                                <TableRow key={r.order_date_local}>
                                                    <TableCell>{r.order_date_local}</TableCell>
                                                    <TableCell className="text-right tabular-nums">
                                                        {format(r[chosen], definition.unit, currency)}
                                                    </TableCell>
                                                </TableRow>
                                            ))}
                                        </TableBody>
                                    </Table>
                                </details>
                            </CardContent>
                        </Card>
                    )}
                    <Card>
                        <CardHeader>
                            <CardTitle>Definitions</CardTitle>
                            <CardDescription>The revenue metrics as the golden query defines them.</CardDescription>
                        </CardHeader>
                        <CardContent>
                            <Table>
                                <TableHeader>
                                    <TableRow>
                                        <TableHead>Metric</TableHead>
                                        <TableHead className="hidden sm:table-cell">Definition</TableHead>
                                        <TableHead className="hidden sm:table-cell">Status</TableHead>
                                    </TableRow>
                                </TableHeader>
                                <TableBody>
                                    {definitions.map((d) => (
                                        <TableRow key={d.name}>
                                            <TableCell className="align-top whitespace-normal">
                                                <div className="font-medium">{d.label}</div>
                                                <Badge variant="outline" className="my-1 capitalize sm:hidden">
                                                    {d.status}
                                                </Badge>
                                                <code className="block text-xs text-muted-foreground">{d.name}</code>
                                                <p className="mt-1 sm:hidden">{d.definition}</p>
                                            </TableCell>
                                            <TableCell className="hidden whitespace-normal sm:table-cell">
                                                {d.definition}
                                            </TableCell>
                                            <TableCell className="hidden align-top sm:table-cell">
                                                <Badge
                                                    variant={d.status === 'approved' ? 'default' : 'outline'}
                                                    className="capitalize"
                                                >
                                                    {d.status}
                                                </Badge>
                                            </TableCell>
                                        </TableRow>
                                    ))}
                                </TableBody>
                            </Table>
                        </CardContent>
                    </Card>
                </>
            )}
        </AppLayout>
    );
}
