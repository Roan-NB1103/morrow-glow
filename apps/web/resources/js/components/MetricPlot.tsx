import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, XAxis, YAxis } from 'recharts';

import {
    type ChartConfig,
    ChartContainer,
    ChartLegend,
    ChartLegendContent,
    ChartTooltip,
    ChartTooltipContent,
} from '@/components/ui/chart';
import { formatValue, type Grain, type Point, pointMark, pointName, type Series, type Unit } from '@/lib/metrics';
import { axisNumber } from '@/lib/resultChart';

/** Up to this many points a line shows each of them. */
const DOTS_UP_TO = 40;
/** Opacity of a bar that is not complete; it still stands out from the grid. */
const CUT_OPACITY = 0.4;

interface DotProps {
    cx?: number;
    cy?: number | null;
    index?: number;
    payload?: Point;
}

// A metric by time, one line or one set of bars for each series. The tables
// below it hold every value, so nothing is readable in the chart only.
export default function MetricPlot({
    kind,
    title,
    points,
    series,
    grain,
    unit,
}: {
    kind: 'line' | 'bar';
    title: string;
    points: Point[];
    series: Series[];
    grain: Grain;
    unit: Unit;
}) {
    const config: ChartConfig = Object.fromEntries(
        series.map((s) => [s.id, { label: s.name, color: `var(--series-${s.color})` }]),
    );
    const names = new Map(series.map((s) => [s.id, s.name]));
    const label = (_: unknown, payload: readonly { payload?: Point }[]) => {
        const point = payload[0]?.payload;
        return point === undefined ? '' : `${pointName(point.start, grain)}${point.complete ? '' : ' (not complete)'}`;
    };
    const tooltip = (
        <ChartTooltipContent
            labelFormatter={label}
            className="max-w-80"
            formatter={(_value, id, item) => (
                <span className="flex flex-1 items-center gap-2">
                    <span
                        aria-hidden
                        className="h-2.5 w-1 shrink-0 rounded-[2px]"
                        style={{ background: `var(--color-${String(id)})` }}
                    />
                    <span className="flex-1 text-muted-foreground">{names.get(String(id))}</span>
                    <span className="font-medium tabular-nums">
                        {formatValue((item.payload as Point).texts[String(id)] ?? null, unit)}
                    </span>
                </span>
            )}
        />
    );
    const mark = (value: number) => (unit.kind === 'percentage' ? formatValue(String(value), unit) : axisNumber(value));
    const shared = { accessibilityLayer: true, data: points, margin: { left: 4, right: 16, top: 8 } };
    const parts = [
        <CartesianGrid key="grid" vertical={false} />,
        <XAxis
            key="x"
            dataKey="start"
            tickLine={false}
            axisLine={false}
            minTickGap={24}
            tickMargin={8}
            tickFormatter={(start: string) => pointMark(start, grain)}
        />,
        <YAxis key="y" tickLine={false} axisLine={false} width={56} tickFormatter={mark} />,
    ];
    const legend = series.length > 1 && (
        <ChartLegend itemSorter={null} content={<ChartLegendContent className="flex-wrap gap-x-4 gap-y-1" />} />
    );
    // A point that is not complete is a ring; one between two gaps has no line to show it.
    const dot = (id: string) =>
        function Dot({ cx, cy, index = 0, payload }: DotProps) {
            const alone = (points[index - 1]?.[id] ?? null) === null && (points[index + 1]?.[id] ?? null) === null;
            if (payload === undefined || typeof cy !== 'number' || payload[id] === null) return <g />;
            if (payload.complete && !alone && points.length > DOTS_UP_TO) return <g />;
            const color = `var(--color-${id})`;
            return payload.complete ? (
                <circle cx={cx} cy={cy} r={4} fill={color} stroke="var(--card)" strokeWidth={2} />
            ) : (
                <circle cx={cx} cy={cy} r={4} fill="var(--card)" stroke={color} strokeWidth={2} />
            );
        };

    return (
        <ChartContainer
            config={config}
            className="aspect-auto h-72 w-full md:h-80"
            aria-label={`${kind === 'line' ? 'Line' : 'Bar'} chart: ${title}. The table below has the values.`}
        >
            {kind === 'line' ? (
                <LineChart {...shared}>
                    {parts}
                    <ChartTooltip content={tooltip} />
                    {legend}
                    {series.map((s) => (
                        <Line
                            key={s.id}
                            dataKey={s.id}
                            name={s.id}
                            type="linear"
                            stroke={`var(--color-${s.id})`}
                            strokeWidth={2}
                            strokeLinecap="round"
                            dot={dot(s.id)}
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
                            key={s.id}
                            dataKey={s.id}
                            name={s.id}
                            fill={`var(--color-${s.id})`}
                            maxBarSize={24}
                            radius={[4, 4, 0, 0]} // px, at the value's end only
                            isAnimationActive={false}
                        >
                            {points.map((p) => (
                                <Cell key={p.start} fillOpacity={p.complete ? 1 : CUT_OPACITY} />
                            ))}
                        </Bar>
                    ))}
                </BarChart>
            )}
        </ChartContainer>
    );
}
