import { Link, router, usePage } from '@inertiajs/react';
import { type ReactNode, useEffect, useMemo, useRef, useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import FirstLoad from '@/components/FirstLoad';
import MetricFilter, { OPERATORS, type Values } from '@/components/MetricFilter';
import MetricPlot from '@/components/MetricPlot';
import { GroupTable, TimeTable } from '@/components/MetricTables';
import { Button, buttonVariants } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import Waiting from '@/components/Waiting';
import AppLayout from '@/layouts/AppLayout';
import { handOver } from '@/lib/editor';
import {
    address,
    CHARTS,
    type Chosen,
    colorsOf,
    datesOf,
    dimensionValues,
    type Filter,
    formatValue,
    type Grain,
    groupNames,
    incompleteNote,
    isDay,
    type Key,
    LAST_DAYS,
    longDay,
    messageOf,
    type Metric,
    type MetricData,
    namesOf,
    periodText,
    pointsOf,
    type Question,
    queryMetric,
    questionOf,
    readChosen,
    readPeriod,
    type Result,
    type Series,
    stepped,
    yearsOf,
} from '@/lib/metrics';
import { cn } from '@/lib/utils';

const FIELD = 'h-8 min-w-0 rounded-md border bg-background px-2 text-sm text-foreground';
/** With more bars than this they get too thin to tell apart on a laptop. */
const BARS_MAX_COUNT = 90;
const OWN_DATES = 'own';

interface Answer {
    asked: Question;
    result: Result;
    series: Series[];
}

function Control({ label, children }: { label: string; children: ReactNode }) {
    return (
        <label className="flex min-w-0 flex-col gap-1 text-xs text-muted-foreground">
            {label}
            {children}
        </label>
    );
}

/** A date that is typed is taken when it is one. */
function DateField({ label, value, onChange }: { label: string; value: string; onChange: (day: string) => void }) {
    const [text, setText] = useState(value);
    useEffect(() => setText(value), [value]);
    return (
        <Control label={label}>
            <input
                type="date"
                className={FIELD}
                value={text}
                onChange={(event) => {
                    setText(event.target.value);
                    if (isDay(event.target.value)) onChange(event.target.value);
                }}
                onBlur={() => setText(value)}
            />
        </Control>
    );
}

function PeriodControl({
    chosen,
    data,
    onChange,
}: {
    chosen: Chosen;
    data: MetricData;
    onChange: (change: Partial<Chosen>) => void;
}) {
    const { period } = chosen;
    const own = typeof period === 'object' && 'start' in period;
    const dates = datesOf(period, data);
    const years = yearsOf(data);
    if (typeof period === 'object' && 'year' in period && !years.includes(period.year)) years.push(period.year);
    const setDate = (change: Partial<typeof dates>) => {
        const next = { ...dates, ...change };
        // The other end follows when they cross.
        if (next.start > next.end) next[change.start === undefined ? 'start' : 'end'] = change.start ?? next.end;
        onChange({ period: next });
    };
    return (
        <>
            <Control label="Period">
                <select
                    className={FIELD}
                    value={own ? OWN_DATES : periodText(period)}
                    onChange={(event) =>
                        onChange({ period: event.target.value === OWN_DATES ? dates : readPeriod(event.target.value) })
                    }
                >
                    {LAST_DAYS.map((days) => (
                        <option key={days} value={`last${days}`}>
                            Last {days} days
                        </option>
                    ))}
                    {years.map((year) => (
                        <option key={year} value={year}>
                            Year {year}
                        </option>
                    ))}
                    <option value="all">All data</option>
                    <option value={OWN_DATES}>Own dates</option>
                </select>
            </Control>
            {own && (
                <>
                    <DateField label="From" value={dates.start} onChange={(start) => setDate({ start })} />
                    <DateField label="To" value={dates.end} onChange={(end) => setDate({ end })} />
                </>
            )}
            {period !== 'all' && (
                <div role="group" aria-label="Move the period" className="flex gap-1">
                    <Button
                        size="sm"
                        variant="outline"
                        aria-label="The period before"
                        title="The period before"
                        onClick={() => onChange({ period: stepped(period, data, -1) })}
                    >
                        ←
                    </Button>
                    <Button
                        size="sm"
                        variant="outline"
                        aria-label="The period after"
                        title="The period after"
                        disabled={dates.end >= data.through}
                        onClick={() => onChange({ period: stepped(period, data, 1) })}
                    >
                        →
                    </Button>
                </div>
            )}
        </>
    );
}

function Explore({ metric, data, listed }: { metric: Metric; data: MetricData; listed: Metric[] }) {
    const { url } = usePage();
    const chosen = useMemo(() => readChosen(url, metric), [url, metric]);
    const question = questionOf(metric, chosen, data);
    const asked = JSON.stringify(question);
    const lost = chosen.lost.length > 0;
    const [answer, setAnswer] = useState<Answer | null>(null);
    const [problem, setProblem] = useState<string | null>(null);
    const [waiting, setWaiting] = useState(true);
    const [values, setValues] = useState<Record<string, Values>>({});
    const [valuesProblem, setValuesProblem] = useState<string | null>(null);
    /** The filter that the dialog changes, by its place; one more than there are for a new one. */
    const [editing, setEditing] = useState<number | null>(null);
    const colors = useRef<{ by: string | null; map: ReadonlyMap<Key, number> }>({ by: null, map: new Map() });

    const go = (next: Chosen, to = metric.name) => {
        const target = address(to, next);
        if (to === metric.name) router.replace({ url: target, preserveState: true, preserveScroll: true });
        else router.visit(target);
    };
    const change = (some: Partial<Chosen>) => go({ ...chosen, ...some });

    useEffect(() => {
        if (lost) return;
        const stop = new AbortController();
        const sent = JSON.parse(asked) as Question;
        setWaiting(true);
        queryMetric(sent, stop.signal)
            .then((result) => {
                const names = groupNames(result);
                const drawn = [...new Set(result.points.map((p) => p.group))].sort((a, b) => a - b);
                const by = sent.dimensions[0] ?? null;
                const before = colors.current.by === by ? colors.current.map : new Map<Key, number>();
                const map = colorsOf(
                    drawn.map((group) => result.groups[group].keys[0]),
                    before,
                );
                colors.current = { by, map };
                const series = drawn.map((group) => ({
                    id: `s${group}`,
                    name: names[group],
                    color: map.get(result.groups[group].keys[0]) as number,
                }));
                setAnswer({ asked: sent, result, series });
                setProblem(null);
                setWaiting(false);
            })
            .catch((e: unknown) => {
                if (stop.signal.aborted) return;
                setProblem(messageOf(e));
                setWaiting(false);
            });
        return () => stop.abort();
    }, [asked, lost]);

    const need = (dimension: string) => {
        setValuesProblem(null);
        if (values[dimension] !== undefined) return;
        dimensionValues(dimension)
            .then((found) => setValues((known) => ({ ...known, [dimension]: found })))
            .catch((e: unknown) => setValuesProblem(messageOf(e)));
    };
    // The names of the filters' keys, when the address brought them.
    const filtered = [...new Set(chosen.filters.map((f) => f.dimension))].join(' ');
    useEffect(() => {
        for (const dimension of filtered.split(' ')) if (dimension !== '') need(dimension);
    }, [filtered]); // eslint-disable-line react-hooks/exhaustive-deps -- once for each dimension

    const labelOf = (dimension: string | null | undefined) =>
        metric.dimensions.find((d) => d.name === dimension)?.label ?? '';
    const describe = (filter: Filter) => {
        const known = values[filter.dimension]?.values ?? [];
        const names = new Map(namesOf(known).map((name, i) => [known[i].key, name]));
        const keys = filter.values.map((key) => names.get(key) ?? key ?? 'No value');
        const operator = OPERATORS.find(([key]) => key === filter.operator)?.[1];
        return `${labelOf(filter.dimension)} ${operator} ${keys.join(', ')}`;
    };
    const setFilter = (place: number, filter: Filter | null) => {
        const filters = [...chosen.filters];
        filters.splice(place, 1, ...(filter === null ? [] : [filter]));
        change({ filters });
        setEditing(null);
    };

    return (
        <>
            <p className="max-w-prose text-sm text-muted-foreground">{metric.description}</p>
            {metric.warnings.map((w) => (
                <p key={w.code} role="status" className="text-sm text-warning">
                    {w.message}
                </p>
            ))}
            <section aria-label="Choices" className="grid gap-3">
                <div className="flex flex-wrap items-end gap-3">
                    <Control label="Metric">
                        <select
                            className={FIELD}
                            value={metric.name}
                            onChange={(event) => go(chosen, event.target.value)}
                        >
                            {listed.map((m) => (
                                <option key={m.name} value={m.name}>
                                    {m.label}
                                </option>
                            ))}
                        </select>
                    </Control>
                    <PeriodControl chosen={chosen} data={data} onChange={change} />
                    <Control label="By">
                        <select
                            className={FIELD}
                            value={chosen.grain}
                            onChange={(event) => change({ grain: event.target.value as Grain })}
                        >
                            {metric.grains.map((grain) => (
                                <option key={grain} value={grain}>
                                    {grain[0].toUpperCase() + grain.slice(1)}
                                </option>
                            ))}
                        </select>
                    </Control>
                    <Control label="Group by">
                        <select
                            className={FIELD}
                            value={chosen.by ?? ''}
                            onChange={(event) => {
                                const by = event.target.value === '' ? null : event.target.value;
                                change({ by, chart: by === null && chosen.chart === 'rank' ? 'line' : chosen.chart });
                            }}
                        >
                            <option value="">Nothing</option>
                            {metric.dimensions.map((d) => (
                                <option key={d.name} value={d.name}>
                                    {d.label}
                                </option>
                            ))}
                        </select>
                    </Control>
                    <div role="group" aria-label="Chart" className="flex gap-1">
                        {CHARTS.map(([key, text]) => (
                            <Button
                                key={key}
                                size="sm"
                                variant={chosen.chart === key ? 'default' : 'outline'}
                                aria-pressed={chosen.chart === key}
                                disabled={key === 'rank' && chosen.by === null}
                                title={
                                    key === 'rank' && chosen.by === null ? 'Group by something to rank it' : undefined
                                }
                                onClick={() => change({ chart: key })}
                            >
                                {text}
                            </Button>
                        ))}
                    </div>
                </div>
                <div role="group" aria-label="Filters" className="flex flex-wrap items-center gap-2">
                    {chosen.filters.map((filter, i) => (
                        <span key={i} className="flex max-w-full items-center rounded-md border bg-card text-sm">
                            <button
                                type="button"
                                title="Change this filter"
                                onClick={() => {
                                    setEditing(i);
                                    need(filter.dimension);
                                }}
                                className="min-w-0 truncate rounded-l-md px-2.5 py-1 hover:bg-accent"
                            >
                                {describe(filter)}
                            </button>
                            <button
                                type="button"
                                aria-label={`Remove the filter ${describe(filter)}`}
                                onClick={() => setFilter(i, null)}
                                className="rounded-r-md border-l px-2 py-1 text-muted-foreground hover:bg-accent"
                            >
                                ×
                            </button>
                        </span>
                    ))}
                    <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                            setValuesProblem(null);
                            setEditing(chosen.filters.length);
                        }}
                    >
                        Add a filter
                    </Button>
                </div>
            </section>
            {editing !== null && (
                <MetricFilter
                    metric={metric}
                    start={chosen.filters[editing] ?? null}
                    values={values}
                    problem={valuesProblem}
                    onNeed={need}
                    onClose={() => setEditing(null)}
                    onApply={(filter) => setFilter(editing, filter)}
                />
            )}
            {lost && (
                <div role="alert" className="grid justify-items-start gap-3 rounded-lg border p-4 text-sm">
                    <p>
                        This address has a filter that does not fit {metric.label}: {chosen.lost.join(' ')}. Without it
                        the numbers count more rows, so none are shown.
                    </p>
                    <Button size="sm" variant="outline" onClick={() => change({ lost: [] })}>
                        Leave the filter out
                    </Button>
                </div>
            )}
            {waiting && !lost && <Waiting reason="query" />}
            {problem !== null && !waiting && !lost && (
                <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/5 p-4 text-sm">
                    {problem}
                </p>
            )}
            {answer === null && waiting && !lost && (
                <div aria-hidden className="h-96 animate-pulse rounded-xl bg-muted motion-reduce:animate-none" />
            )}
            {answer !== null && !lost && (waiting || problem === null) && (
                <div aria-busy={waiting} className={cn('transition-opacity', waiting && 'opacity-50')}>
                    <Shown metric={metric} answer={answer} chart={chosen.chart} labelOf={labelOf} />
                </div>
            )}
        </>
    );
}

// The answer, drawn as it was asked: while the next one is on its way the choices are ahead of it.
function Shown({
    metric,
    answer: { asked, result, series },
    chart,
    labelOf,
}: {
    metric: Metric;
    answer: Answer;
    chart: Chosen['chart'];
    labelOf: (dimension: string | undefined) => string;
}) {
    const { unit } = result.metrics[0];
    const { grain } = asked;
    const grouped = asked.dimensions.length > 0;
    const dimension = labelOf(asked.dimensions[0]);
    const points = useMemo(() => pointsOf(result, grain, grouped), [result, grain, grouped]);
    const drawn = grouped ? series : [{ id: 's0', name: metric.label, color: 1 }];
    const title = `${metric.label} by ${grain}${grouped ? ` and ${dimension.toLowerCase()}` : ''}`;
    // An order has several products: the groups' numbers add up to more than there are.
    const inGroups = result.groups.reduce((sum, g) => sum + Number(g.values[0] ?? 0), 0);
    const overlapping = grouped && unit.kind === 'count' && inGroups > Number(result.total[0]);
    const byTime = chart === 'line' || chart === 'bar';
    const notes = [
        incompleteNote(result, grain, chart),
        byTime &&
            grouped &&
            result.groups_count > series.length &&
            `The ${series.length} largest of ${result.groups_count} are drawn. Rank and Table show more.`,
        chart === 'bar' &&
            points.length * drawn.length > BARS_MAX_COUNT &&
            'Many bars: a line, or a longer step than this one, is easier to read.',
        !byTime &&
            grouped &&
            result.groups_count > result.groups.length &&
            `The ${result.groups.length} largest of ${result.groups_count} are listed.`,
        overlapping && 'What is in two groups counts in both, but once in the total.',
    ].filter((note) => typeof note === 'string');

    if (result.line.length === 0) {
        return (
            <p className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">
                No data from {longDay(result.period.start)} to {longDay(result.period.end)} with these choices.
            </p>
        );
    }
    return (
        <Card>
            <CardContent className="grid gap-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                        <p className="text-sm text-muted-foreground">
                            {metric.label}, {longDay(result.period.start)} to {longDay(result.period.end)}
                        </p>
                        <p className="text-3xl font-semibold">{formatValue(result.total[0], unit)}</p>
                    </div>
                    <Button
                        size="sm"
                        variant="outline"
                        onClick={() => {
                            handOver(result.sql);
                            router.visit('/editor');
                        }}
                    >
                        Open in SQL editor
                    </Button>
                </div>
                <figure className="grid min-w-0 gap-3">
                    <figcaption className="text-sm font-medium">
                        {chart === 'rank' ? `${metric.label} by ${dimension.toLowerCase()}` : title}
                    </figcaption>
                    {byTime && (
                        <MetricPlot
                            kind={chart}
                            title={title}
                            points={points}
                            series={drawn}
                            grain={grain}
                            unit={unit}
                        />
                    )}
                    {!byTime && grouped && (
                        <GroupTable
                            result={result}
                            unit={unit}
                            label={metric.label}
                            dimension={dimension}
                            bars={chart === 'rank'}
                        />
                    )}
                    {notes.length > 0 && (
                        <ul className="grid gap-1 text-xs text-muted-foreground">
                            {notes.map((note) => (
                                <li key={note}>{note}</li>
                            ))}
                        </ul>
                    )}
                </figure>
                {chart !== 'rank' && (
                    <details open={chart === 'table'} className="grid gap-2">
                        <summary className="mb-2 cursor-pointer text-sm text-muted-foreground">
                            {title}, as a table
                        </summary>
                        <TimeTable
                            result={result}
                            grain={grain}
                            unit={unit}
                            label={metric.label}
                            series={grouped ? series : []}
                        />
                    </details>
                )}
            </CardContent>
        </Card>
    );
}

// One metric: by time, by group and with filters (ADR-0025). The address holds every choice.
export default function MetricExplorePage({
    metrics,
    error,
    metric: name,
}: {
    metrics: { metrics: Metric[] } | null;
    error: string | null;
    metric: string;
}) {
    const listed = metrics?.metrics ?? [];
    const metric = listed.find((m) => m.name === name);
    return (
        <AppLayout
            title={metric?.label ?? 'Metric'}
            actions={
                <Link href="/metrics" className={buttonVariants({ variant: 'outline' })}>
                    All metrics
                </Link>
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
        </AppLayout>
    );
}
