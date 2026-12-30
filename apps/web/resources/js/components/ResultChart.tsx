import { type ReactNode, useMemo, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Line, LineChart, XAxis, YAxis } from 'recharts';

import {
    type ChartConfig,
    ChartContainer,
    ChartLegend,
    ChartLegendContent,
    ChartTooltip,
    ChartTooltipContent,
} from '@/components/ui/chart';
import type { QueryResult } from '@/lib/editor';
import {
    axisNumber,
    chartData,
    type Choice,
    firstChoice,
    isNumber,
    marks,
    type Point,
    timeLabels,
} from '@/lib/resultChart';

const SELECT = 'h-8 max-w-48 min-w-0 rounded-md border bg-background px-2 text-sm text-foreground';
/** Marks of a time or number axis: about one per 6 rem on a laptop, thinned out on a phone. */
const AXIS_MARKS = 8;
/** Up to this many points a line also shows each point. */
const DOTS_UP_TO = 40;
/** Characters of a name on the x axis; the tooltip shows all of it. */
const NAME_CHARS = 14;

function Choose({ label, children }: { label: string; children: ReactNode }) {
    return (
        <label className="flex min-w-0 flex-col gap-1 text-xs text-muted-foreground">
            {label}
            {children}
        </label>
    );
}

// A line or bar chart of a query result. The Table tab beside it holds every
// value, so nothing is readable in the chart only.
export default function ResultChart({ result }: { result: QueryResult }) {
    const [choice, setChoice] = useState<Choice | null>(() => firstChoice(result));
    const data = useMemo(() => (choice === null ? null : chartData(result, choice)), [result, choice]);
    if (choice === null || data === null) {
        return (
            <p className="py-8 text-center text-sm text-muted-foreground">
                A chart needs a column of numbers and one more column. This result has none to draw.
            </p>
        );
    }
    const { columns } = result;
    const { points, series, scale } = data;
    const set = (change: Partial<Choice>) => setChoice({ ...choice, ...change });
    const config: ChartConfig = Object.fromEntries(
        series.map((s, i) => [s.key, { label: s.name, color: `var(--series-${i + 1})` }]),
    );
    const title = `${columns[choice.y].name} by ${columns[choice.x].name}${
        choice.series === null ? '' : ` and ${columns[choice.series].name}`
    }`;
    const notes = [
        data.seriesTotal > series.length &&
            `The ${series.length} largest of ${data.seriesTotal} series are drawn; the others are in the table.`,
        data.groupsTotal > points.length &&
            `The first ${points.length} of ${data.groupsTotal} groups are drawn; a line chart shows all of them.`,
        data.added &&
            `Rows with the same ${columns[choice.x].name} are added up${choice.series === null ? '; choose a series to tell them apart' : ''}.`,
        data.skipped > 0 && `${data.skipped} ${data.skipped === 1 ? 'row has' : 'rows have'} no value to draw.`,
        result.truncated && `Only the first ${result.rows.length} rows of the query are drawn.`,
    ].filter((note) => note !== false);

    const label = (_: unknown, payload: readonly { payload?: Point }[]) => payload[0]?.payload?.label ?? '';
    const tooltip = <ChartTooltipContent indicator="line" labelFormatter={label} className="max-w-72" />;
    const shared = { accessibilityLayer: true, data: points, margin: { left: 4, right: 16, top: 8 } };
    const formatTime = timeLabels(Number(points[0]?.x), Number(points.at(-1)?.x));
    const parts = [
        <CartesianGrid key="grid" vertical={false} />,
        <XAxis
            key="x"
            dataKey="x"
            tickLine={false}
            axisLine={false}
            minTickGap={16}
            tickMargin={8}
            {...(scale === 'names'
                ? {
                      tickFormatter: (name: string) =>
                          name.length > NAME_CHARS ? `${name.slice(0, NAME_CHARS - 1)}…` : name,
                  }
                : {
                      type: 'number' as const,
                      scale: scale === 'time' ? ('time' as const) : ('linear' as const),
                      domain: ['dataMin', 'dataMax'] as const,
                      ticks: scale === 'time' ? marks(points, AXIS_MARKS) : undefined,
                      tickFormatter: scale === 'time' ? formatTime : axisNumber,
                  })}
        />,
        <YAxis key="y" tickLine={false} axisLine={false} width={56} tickFormatter={axisNumber} />,
    ];
    const legend = series.length > 1 && (
        <ChartLegend itemSorter={null} content={<ChartLegendContent className="flex-wrap gap-x-4 gap-y-1" />} />
    );

    return (
        <div className="grid gap-3">
            <div role="group" aria-label="Chart settings" className="flex flex-wrap items-end gap-3">
                <Choose label="Type">
                    <select
                        className={SELECT}
                        value={choice.kind}
                        onChange={(e) => set({ kind: e.target.value as Choice['kind'] })}
                    >
                        <option value="line">Line</option>
                        <option value="bar">Bar</option>
                    </select>
                </Choose>
                <Choose label="X axis">
                    <select className={SELECT} value={choice.x} onChange={(e) => set({ x: Number(e.target.value) })}>
                        {columns.map((c, i) => (
                            <option key={i} value={i}>
                                {c.name}
                            </option>
                        ))}
                    </select>
                </Choose>
                <Choose label="Y axis">
                    <select className={SELECT} value={choice.y} onChange={(e) => set({ y: Number(e.target.value) })}>
                        {columns.map((c, i) =>
                            isNumber(c) ? (
                                <option key={i} value={i}>
                                    {c.name}
                                </option>
                            ) : null,
                        )}
                    </select>
                </Choose>
                <Choose label="Series (optional)">
                    <select
                        className={SELECT}
                        value={choice.series ?? ''}
                        onChange={(e) => set({ series: e.target.value === '' ? null : Number(e.target.value) })}
                    >
                        <option value="">None</option>
                        {columns.map((c, i) => (
                            <option key={i} value={i}>
                                {c.name}
                            </option>
                        ))}
                    </select>
                </Choose>
            </div>
            <figure className="grid min-w-0 gap-2">
                <figcaption className="text-sm font-medium">{title}</figcaption>
                {points.length === 0 ? (
                    <p className="py-8 text-center text-sm text-muted-foreground">
                        These columns have no value to draw.
                    </p>
                ) : (
                    <ChartContainer
                        config={config}
                        className="aspect-auto h-72 w-full md:h-80"
                        aria-label={`${choice.kind === 'line' ? 'Line' : 'Bar'} chart: ${title}. The Table tab has the values.`}
                    >
                        {choice.kind === 'line' ? (
                            <LineChart {...shared}>
                                {parts}
                                <ChartTooltip content={tooltip} />
                                {legend}
                                {series.map((s) => (
                                    <Line
                                        key={s.key}
                                        dataKey={s.key}
                                        name={s.key}
                                        type="linear"
                                        stroke={`var(--color-${s.key})`}
                                        strokeWidth={2}
                                        strokeLinecap="round"
                                        dot={
                                            points.length <= DOTS_UP_TO && {
                                                r: 4, // px; the 2 px ring keeps crossing lines apart
                                                fill: `var(--color-${s.key})`,
                                                stroke: 'var(--card)',
                                                strokeWidth: 2,
                                            }
                                        }
                                        connectNulls
                                        isAnimationActive={false}
                                    />
                                ))}
                            </LineChart>
                        ) : (
                            <BarChart {...shared} barGap={2}>
                                {parts}
                                <ChartTooltip cursor={{ fill: 'var(--muted)', opacity: 0.6 }} content={tooltip} />
                                {legend}
                                {series.map((s) => (
                                    <Bar
                                        key={s.key}
                                        dataKey={s.key}
                                        name={s.key}
                                        fill={`var(--color-${s.key})`}
                                        maxBarSize={24}
                                        radius={[4, 4, 0, 0]} // px, at the value's end only
                                        isAnimationActive={false}
                                    />
                                ))}
                            </BarChart>
                        )}
                    </ChartContainer>
                )}
                {notes.length > 0 && (
                    <ul className="text-xs text-muted-foreground">
                        {notes.map((note) => (
                            <li key={note}>{note}</li>
                        ))}
                    </ul>
                )}
            </figure>
        </div>
    );
}
