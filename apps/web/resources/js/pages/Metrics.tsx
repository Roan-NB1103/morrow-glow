import { Link, router } from '@inertiajs/react';

import ControlPlaneError from '@/components/ControlPlaneError';
import FirstLoad from '@/components/FirstLoad';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import AppLayout from '@/layouts/AppLayout';
import { longDay, type Metric } from '@/lib/metrics';

function State({ metric }: { metric: Metric }) {
    if (metric.problem !== null) return <span className="text-destructive">{metric.problem}</span>;
    if (metric.data === null) return <FirstLoad />;
    const { through, complete_through } = metric.data;
    return complete_through === null
        ? `Data up to ${longDay(through)}`
        : `Complete data up to ${longDay(complete_through)}`;
}

// The metrics that can be explored, by category (ADR-0025).
export default function MetricsPage({
    metrics,
    error,
}: {
    metrics: { metrics: Metric[] } | null;
    error: string | null;
}) {
    const listed = metrics?.metrics ?? [];
    const categories = [...new Set(listed.map((m) => m.category))];
    return (
        <AppLayout
            title="Metrics"
            actions={
                <Button variant="outline" onClick={() => router.reload()}>
                    Refresh
                </Button>
            }
        >
            {error !== null && <ControlPlaneError error={error} />}
            {metrics !== null && (
                <p className="max-w-prose text-sm text-muted-foreground">
                    Numbers with one agreed meaning. Open one to see it by time, to group it and to filter it.
                </p>
            )}
            {categories.map((category) => (
                <section key={category} aria-label={category} className="grid gap-3">
                    <h2 className="text-sm font-semibold">{category}</h2>
                    <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                        {listed
                            .filter((m) => m.category === category)
                            .map((metric) => (
                                <li key={metric.name}>
                                    <Card
                                        size="sm"
                                        className="relative h-full focus-within:ring-ring hover:bg-accent/40"
                                    >
                                        <CardHeader>
                                            <CardTitle className="flex items-center gap-2">
                                                <Link
                                                    href={`/metrics/explore/${metric.name}`}
                                                    className="outline-none after:absolute after:inset-0"
                                                >
                                                    {metric.label}
                                                </Link>
                                                {metric.custom && <Badge variant="outline">Yours</Badge>}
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
                                        </CardContent>
                                    </Card>
                                </li>
                            ))}
                    </ul>
                </section>
            ))}
        </AppLayout>
    );
}
