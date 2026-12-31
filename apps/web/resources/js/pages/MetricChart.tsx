import { Link, router, usePage } from '@inertiajs/react';
import { useMemo, useState } from 'react';

import ConfirmDelete from '@/components/ConfirmDelete';
import ControlPlaneError from '@/components/ControlPlaneError';
import FirstLoad from '@/components/FirstLoad';
import MetricExplorer from '@/components/MetricExplorer';
import SaveChart from '@/components/SaveChart';
import { Button, buttonVariants } from '@/components/ui/button';
import AppLayout from '@/layouts/AppLayout';
import {
    chartAddress,
    type Chosen,
    chosenOf,
    deleteChart,
    type Metric,
    type MetricData,
    readChosen,
    type SavedChart,
    settingsOf,
} from '@/lib/metrics';

interface Saving {
    chosen: Chosen;
    /** The chart to change; null for a new one. */
    into: SavedChart | null;
}

function Shown({
    chart,
    metric,
    data,
    listed,
}: {
    chart: SavedChart;
    metric: Metric;
    data: MetricData;
    listed: Metric[];
}) {
    const { url } = usePage();
    const opened = useMemo(() => chosenOf(chart, metric), [chart, metric]);
    const chosen = useMemo(() => (url.includes('?') ? readChosen(url, metric) : opened), [url, metric, opened]);
    const [saving, setSaving] = useState<Saving | null>(null);
    const text = (some: Chosen, name: string) => JSON.stringify(settingsOf('', name, some));
    const changed = metric.name !== chart.metric || text(chosen, metric.name) !== text(opened, chart.metric);
    return (
        <>
            {chart.definition_changed && (
                <p role="status" className="text-sm text-warning">
                    The definition changed after this chart was saved. The numbers follow the new one; save the chart
                    again to take this note away.
                </p>
            )}
            <MetricExplorer
                metric={metric}
                data={data}
                listed={listed}
                chosen={chosen}
                addressOf={(name, next) => chartAddress(chart.id, name, next)}
                tools={(now) => {
                    const fits = now.lost.length === 0;
                    return (
                        <>
                            <Button
                                size="sm"
                                variant={changed || chart.definition_changed ? 'default' : 'outline'}
                                disabled={!fits}
                                onClick={() => setSaving({ chosen: now, into: chart })}
                            >
                                {changed ? 'Save changes' : chart.definition_changed ? 'Save again' : 'Rename'}
                            </Button>
                            {changed && (
                                <>
                                    <Button
                                        size="sm"
                                        variant="outline"
                                        disabled={!fits}
                                        onClick={() => setSaving({ chosen: now, into: null })}
                                    >
                                        Save as a new chart
                                    </Button>
                                    <span role="status" className="text-xs text-muted-foreground">
                                        Changed, not saved
                                    </span>
                                </>
                            )}
                        </>
                    );
                }}
            />
            {saving !== null && (
                <SaveChart
                    metric={metric}
                    chosen={saving.chosen}
                    data={data}
                    saved={saving.into}
                    onSaved={(saved) => {
                        setSaving(null);
                        router.visit(`/metrics/charts/${saved.id}`);
                    }}
                    onClose={() => setSaving(null)}
                />
            )}
        </>
    );
}

// A saved chart (ADR-0025, decision 9): its choices, with today's numbers. Other choices are in the
// address until they are saved.
export default function MetricChartPage({
    metrics,
    error,
    charts,
    chart: id,
}: {
    metrics: { metrics: Metric[] } | null;
    error: string | null;
    charts: { charts: SavedChart[] } | null;
    chart: string;
}) {
    const { url } = usePage();
    const [deleting, setDeleting] = useState(false);
    const listed = metrics?.metrics ?? [];
    const chart = charts?.charts.find((c) => c.id === id);
    const name = new URLSearchParams(url.split('?')[1] ?? '').get('metric') ?? chart?.metric;
    const metric = listed.find((m) => m.name === name);
    const usable = metric !== undefined && metric.problem === null;
    return (
        <AppLayout
            title={chart?.name ?? 'Chart'}
            actions={
                <span className="flex flex-wrap gap-2">
                    {chart !== undefined && (
                        <Button variant="outline" onClick={() => setDeleting(true)}>
                            Delete chart
                        </Button>
                    )}
                    <Link href="/metrics" className={buttonVariants({ variant: 'outline' })}>
                        All metrics
                    </Link>
                </span>
            }
        >
            {error !== null && <ControlPlaneError error={error} />}
            {chart !== undefined && metrics !== null && !usable && (
                <div role="alert" className="grid justify-items-start gap-3 rounded-lg border p-4 text-sm">
                    <p>{metric?.problem ?? chart.problem ?? `The metric ${name} does not exist.`}</p>
                    <p className="text-muted-foreground">
                        Saved: {chart.metric} by {chart.grain}
                        {chart.dimension !== null && ` and ${chart.dimension}`}
                        {chart.filters.map(
                            (f) =>
                                `, ${f.dimension} ${f.operator.replace('_', ' ')} ${f.values.map((v) => v ?? 'no value').join(', ')}`,
                        )}
                    </p>
                    <label className="grid gap-1 text-xs text-muted-foreground">
                        Choose another metric
                        <select
                            className="h-8 rounded-md border bg-background px-2 text-sm text-foreground"
                            value=""
                            onChange={(event) => {
                                const next = listed.find((m) => m.name === event.target.value);
                                if (next) router.visit(chartAddress(chart.id, next.name, chosenOf(chart, next)));
                            }}
                        >
                            <option value="" disabled>
                                Choose one
                            </option>
                            {listed
                                .filter((m) => m.problem === null)
                                .map((m) => (
                                    <option key={m.name} value={m.name}>
                                        {m.label}
                                    </option>
                                ))}
                        </select>
                    </label>
                </div>
            )}
            {usable && metric.data === null && (
                <p className="text-sm text-muted-foreground">
                    <FirstLoad />
                </p>
            )}
            {chart !== undefined && usable && metric.data !== null && (
                <Shown
                    key={`${chart.version} ${metric.name}`}
                    chart={chart}
                    metric={metric}
                    data={metric.data}
                    listed={listed}
                />
            )}
            {deleting && (
                <ConfirmDelete
                    title={`Delete the chart ${chart?.name}?`}
                    remove={() => deleteChart(id)}
                    onDone={() => router.visit('/metrics')}
                    onClose={() => setDeleting(false)}
                >
                    The metric and the data stay.
                </ConfirmDelete>
            )}
        </AppLayout>
    );
}
