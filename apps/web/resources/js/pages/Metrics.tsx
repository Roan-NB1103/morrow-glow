import { Link, router } from '@inertiajs/react';
import { useState } from 'react';

import ConfirmDelete from '@/components/ConfirmDelete';
import ControlPlaneError from '@/components/ControlPlaneError';
import FirstLoad from '@/components/FirstLoad';
import { Badge } from '@/components/ui/badge';
import { Button, buttonVariants } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import AppLayout from '@/layouts/AppLayout';
import { CHARTS, deleteMetric, inDevelopment, longDay, type Metric, type SavedChart } from '@/lib/metrics';

function State({ metric }: { metric: Metric }) {
    if (metric.problem !== null) return <span className="text-destructive">{metric.problem}</span>;
    if (metric.data === null) return <FirstLoad />;
    const { through, complete_through } = metric.data;
    return complete_through === null
        ? `Data up to ${longDay(through)}`
        : `Complete data up to ${longDay(complete_through)}`;
}

function Charts({ charts, listed }: { charts: SavedChart[]; listed: Metric[] }) {
    return (
        <section aria-label="Saved charts" className="grid gap-3">
            <h2 className="text-sm font-semibold">Saved charts</h2>
            <ul className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
                {charts.map((chart) => (
                    <li key={chart.id} className="relative rounded-lg border p-3 text-sm hover:bg-accent/40">
                        <Link
                            href={`/metrics/charts/${chart.id}`}
                            className="font-medium outline-none after:absolute after:inset-0 after:rounded-lg focus-visible:after:ring-2 focus-visible:after:ring-ring"
                        >
                            {chart.name}
                        </Link>
                        <p className="text-xs text-muted-foreground">
                            {listed.find((m) => m.name === chart.metric)?.label ?? chart.metric} by {chart.grain},{' '}
                            {CHARTS.find(([key]) => key === chart.chart)?.[1].toLowerCase()}
                        </p>
                        {chart.problem !== null && <p className="text-xs text-destructive">{chart.problem}</p>}
                        {chart.problem === null && chart.definition_changed && (
                            <p className="text-xs text-warning">The definition changed after it was saved.</p>
                        )}
                    </li>
                ))}
            </ul>
        </section>
    );
}

// The saved charts and the metrics that can be explored, by category (ADR-0025).
export default function MetricsPage({
    metrics,
    error,
    charts,
    charts_error,
}: {
    metrics: { metrics: Metric[] } | null;
    error: string | null;
    charts: { charts: SavedChart[] } | null;
    charts_error: string | null;
}) {
    const listed = metrics?.metrics ?? [];
    /** A person's metric whose name the project has taken since: it is only listed, to be deleted. */
    const isUnused = (metric: Metric) => metric.custom && listed.find((m) => m.name === metric.name) !== metric;
    const [deleting, setDeleting] = useState<Metric | null>(null);
    const categories = [...new Set(listed.map((m) => m.category))];
    return (
        <AppLayout
            title="Metrics"
            actions={
                <span className="flex flex-wrap gap-2">
                    <Link href="/metrics/define" className={buttonVariants()}>
                        Define a metric
                    </Link>
                    <Link href="/metrics/tables" className={buttonVariants({ variant: 'outline' })}>
                        What tables mean
                    </Link>
                    <Button variant="outline" onClick={() => router.reload()}>
                        Refresh
                    </Button>
                </span>
            }
        >
            {error !== null && <ControlPlaneError error={error} />}
            {metrics !== null && (
                <p className="max-w-prose text-sm text-muted-foreground">
                    Numbers with one agreed meaning. Open one to see it by time, to group it and to filter it.
                </p>
            )}
            {error === null && charts_error !== null && <ControlPlaneError error={charts_error} />}
            {charts !== null && charts.charts.length > 0 && <Charts charts={charts.charts} listed={listed} />}
            {categories.map((category) => (
                <section key={category} aria-label={category} className="grid gap-3">
                    <h2 className="text-sm font-semibold">{category}</h2>
                    <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                        {listed
                            .filter((m) => m.category === category)
                            .map((metric) => (
                                <li key={`${metric.name} ${isUnused(metric)}`}>
                                    <Card
                                        size="sm"
                                        className="relative h-full focus-within:ring-ring hover:bg-accent/40"
                                    >
                                        <CardHeader>
                                            <CardTitle className="flex items-center gap-2">
                                                {isUnused(metric) ? (
                                                    metric.label
                                                ) : (
                                                    <Link
                                                        href={`/metrics/explore/${metric.name}`}
                                                        className="outline-none after:absolute after:inset-0"
                                                    >
                                                        {metric.label}
                                                    </Link>
                                                )}
                                                {metric.custom && <Badge variant="outline">Yours</Badge>}
                                                {inDevelopment(metric) && (
                                                    <Badge variant="outline">In development</Badge>
                                                )}
                                            </CardTitle>
                                            <CardDescription>{metric.description}</CardDescription>
                                        </CardHeader>
                                        <CardContent className="mt-auto grid gap-1 text-xs text-muted-foreground">
                                            <p>
                                                <State metric={metric} />
                                            </p>
                                            {metric.warnings.map((w) => (
                                                <p key={w.code} className="text-warning">
                                                    {w.message}
                                                </p>
                                            ))}
                                            {isUnused(metric) && (
                                                <Button size="sm" variant="outline" onClick={() => setDeleting(metric)}>
                                                    Delete {metric.label}
                                                </Button>
                                            )}
                                        </CardContent>
                                    </Card>
                                </li>
                            ))}
                    </ul>
                </section>
            ))}
            {deleting !== null && (
                <ConfirmDelete
                    title={`Delete your ${deleting.label}?`}
                    remove={() => deleteMetric(deleting.name)}
                    onDone={() => {
                        setDeleting(null);
                        router.reload();
                    }}
                    onClose={() => setDeleting(null)}
                >
                    The project&apos;s metric {deleting.name} stays.
                </ConfirmDelete>
            )}
        </AppLayout>
    );
}
