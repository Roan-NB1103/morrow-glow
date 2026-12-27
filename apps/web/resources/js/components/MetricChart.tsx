import { CartesianGrid, Line, LineChart, XAxis, YAxis } from 'recharts';

import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from '@/components/ui/chart';

// One metric over the order dates: a single series, so no legend; the
// tooltip names the metric and the date.
export default function MetricChart({ rows, label }: { rows: { date: string; value: number }[]; label: string }) {
    const config = { value: { label, color: 'var(--chart-4)' } } satisfies ChartConfig;
    return (
        <ChartContainer config={config} className="aspect-auto h-64 w-full" aria-label={`${label} per day`}>
            <LineChart accessibilityLayer data={rows} margin={{ left: 4, right: 12, top: 8 }}>
                <CartesianGrid vertical={false} />
                <XAxis
                    dataKey="date"
                    tickLine={false}
                    axisLine={false}
                    minTickGap={24}
                    tickFormatter={(d: string) => d.slice(5)} // MM-DD of a YYYY-MM-DD day
                />
                <YAxis
                    tickLine={false}
                    axisLine={false}
                    width={64}
                    tickFormatter={(v: number) => v.toLocaleString('en-US')}
                />
                <ChartTooltip content={<ChartTooltipContent />} />
                <Line
                    dataKey="value"
                    type="linear"
                    stroke="var(--color-value)"
                    strokeWidth={2}
                    dot={false}
                    isAnimationActive={false}
                />
            </LineChart>
        </ChartContainer>
    );
}
