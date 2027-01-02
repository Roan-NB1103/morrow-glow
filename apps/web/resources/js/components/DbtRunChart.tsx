import { Bar, BarChart, XAxis, YAxis } from 'recharts';

import {
    type ChartConfig,
    ChartContainer,
    ChartLegend,
    ChartLegendContent,
    ChartTooltip,
    ChartTooltipContent,
} from '@/components/ui/chart';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

// dbt's run results, counted per resource type and status by the dbt connector
// (`results` in the newest job-run's attributes). Statuses map onto four
// states, drawn in a fixed order with the reserved status colors; skipped is neutral.
const STATES = ['passed', 'warned', 'failed', 'skipped'] as const;
type State = (typeof STATES)[number];

const STATE_OF: Record<string, State> = {
    success: 'passed',
    pass: 'passed',
    warn: 'warned',
    error: 'failed',
    fail: 'failed',
    'runtime error': 'failed',
    skipped: 'skipped',
};

const config = {
    passed: { label: 'Passed', color: 'var(--mg-success)' },
    warned: { label: 'Warned', color: 'var(--mg-warning)' },
    failed: { label: 'Failed', color: 'var(--mg-danger)' },
    skipped: { label: 'Skipped', color: 'var(--mg-text-muted)' },
} satisfies ChartConfig;

type Row = { type: string } & Record<State, number>;

export function dbtRows(results: unknown): Row[] {
    if (results === null || typeof results !== 'object') return [];
    return Object.entries(results as Record<string, unknown>).map(([type, counts]) => {
        const row: Row = { type: type.replace('_', ' '), passed: 0, warned: 0, failed: 0, skipped: 0 };
        for (const [status, n] of Object.entries((counts ?? {}) as Record<string, unknown>)) {
            if (typeof n === 'number') row[STATE_OF[status] ?? 'failed'] += n;
        }
        return row;
    });
}

export default function DbtRunChart({ results }: { results: unknown }) {
    const rows = dbtRows(results);
    if (rows.length === 0) return <p className="text-sm text-muted-foreground">No dbt run recorded.</p>;
    return (
        <div className="space-y-3">
            <ChartContainer config={config} className="aspect-auto h-44 w-full">
                <BarChart accessibilityLayer data={rows} layout="vertical" margin={{ left: 8, right: 8 }}>
                    <YAxis dataKey="type" type="category" tickLine={false} axisLine={false} width={72} />
                    <XAxis type="number" allowDecimals={false} tickLine={false} axisLine={false} />
                    <ChartTooltip cursor={false} content={<ChartTooltipContent />} />
                    <ChartLegend
                        content={<ChartLegendContent />}
                        itemSorter={(item) => STATES.indexOf(item.dataKey as State)}
                    />
                    {STATES.map((state) => (
                        <Bar
                            key={state}
                            dataKey={state}
                            stackId="run"
                            fill={`var(--color-${state})`}
                            stroke="var(--background)"
                            strokeWidth={2}
                            barSize={18}
                        />
                    ))}
                </BarChart>
            </ChartContainer>
            <details className="text-sm">
                <summary className="cursor-pointer text-muted-foreground">Show as table</summary>
                <Table>
                    <TableHeader>
                        <TableRow>
                            <TableHead>Type</TableHead>
                            {STATES.map((state) => (
                                <TableHead key={state} className="text-right">
                                    {config[state].label}
                                </TableHead>
                            ))}
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {rows.map((row) => (
                            <TableRow key={row.type}>
                                <TableCell className="capitalize">{row.type}</TableCell>
                                {STATES.map((state) => (
                                    <TableCell key={state} className="text-right tabular-nums">
                                        {row[state]}
                                    </TableCell>
                                ))}
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            </details>
        </div>
    );
}
