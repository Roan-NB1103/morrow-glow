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
    address,
    type Chosen,
    deleteMetric,
    type Metric,
    type MetricData,
    readChosen,
    type SavedChart,
} from '@/lib/metrics';

function Explore({ metric, data, listed }: { metric: Metric; data: MetricData; listed: Metric[] }) {
    const { url } = usePage();
    const chosen = useMemo(() => readChosen(url, metric), [url, metric]);
    const [saving, setSaving] = useState<Chosen | null>(null);
    return (
        <>
            <MetricExplorer
                metric={metric}
                data={data}
                listed={listed}
                chosen={chosen}
                addressOf={address}
                tools={(now) => (
                    <Button size="sm" disabled={now.lost.length > 0} onClick={() => setSaving(now)}>
                        Save this chart
                    </Button>
                )}
            />
            {saving !== null && (
                <SaveChart
                    metric={metric}
                    chosen={saving}
                    data={data}
                    saved={null}
                    onSaved={(chart) => router.visit(`/metrics/charts/${chart.id}`)}
                    onClose={() => setSaving(null)}
                />
            )}
        </>
    );
}

// One metric to look at; a person's own can be changed and deleted here.
export default function MetricExplorePage({
    metrics,
    error,
    metric: name,
    charts,
}: {
    metrics: { metrics: Metric[] } | null;
    error: string | null;
    metric: string;
    charts: { charts: SavedChart[] } | null;
}) {
    const listed = metrics?.metrics ?? [];
    const metric = listed.find((m) => m.name === name);
    const [deleting, setDeleting] = useState(false);
    const using = (charts?.charts ?? []).filter((c) => c.metric === name).map((c) => c.name);
    return (
        <AppLayout
            title={metric?.label ?? 'Metric'}
            actions={
                <span className="flex flex-wrap gap-2">
                    {metric?.custom && (
                        <>
                            <Link href={`/metrics/define/${name}`} className={buttonVariants({ variant: 'outline' })}>
                                Change metric
                            </Link>
                            <Button variant="outline" onClick={() => setDeleting(true)}>
                                Delete metric
                            </Button>
                        </>
                    )}
                    <Link href="/metrics" className={buttonVariants({ variant: 'outline' })}>
                        All metrics
                    </Link>
                </span>
            }
        >
            {error !== null && <ControlPlaneError error={error} />}
            {metric?.problem && (
                <p role="alert" className="text-sm text-destructive">
                    {metric.problem}
                </p>
            )}
            {metric !== undefined && metric.data === null && metric.problem === null && (
                <p className="text-sm text-muted-foreground">
                    <FirstLoad />
                </p>
            )}
            {metric !== undefined && metric.data !== null && metric.problem === null && (
                <Explore key={metric.name} metric={metric} data={metric.data} listed={listed} />
            )}
            {deleting && (
                <ConfirmDelete
                    title={`Delete the metric ${metric?.label ?? name}?`}
                    remove={() => deleteMetric(name)}
                    onDone={() => router.visit('/metrics')}
                    onClose={() => setDeleting(false)}
                >
                    {using.length === 0
                        ? 'The data stays. No saved chart uses it.'
                        : `The data stays. These saved charts will show no numbers: ${using.join(', ')}.`}
                </ConfirmDelete>
            )}
        </AppLayout>
    );
}
