import { Link } from '@inertiajs/react';

import ControlPlaneError from '@/components/ControlPlaneError';
import { Badge } from '@/components/ui/badge';
import { buttonVariants } from '@/components/ui/button';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import AppLayout from '@/layouts/AppLayout';
import { type MetricTable, tablePath } from '@/lib/metrics';

function State({ table }: { table: MetricTable }) {
    if (table.problem !== null) return <span className="text-destructive">{table.problem}</span>;
    if (!table.built) return 'Not built yet: run it first';
    if (table.meaning === null) return 'Not said yet';
    const { key, date_column } = table.meaning;
    const rows = key.length === 0 ? 'no key' : `one row per ${key.join(', ')}`;
    return `${rows}; ${date_column === null ? 'no date, so no metrics of its own' : `by ${date_column}`}`;
}

// The tables that metrics can use, and what each one means (ADR-0025, decision 4).
export default function TableMeanings({
    tables,
    error,
}: {
    tables: { tables: MetricTable[] } | null;
    error: string | null;
}) {
    // A person's own first: those can be changed.
    const listed = [...(tables?.tables ?? [])].sort((a, b) => Number(a.declared) - Number(b.declared));
    return (
        <AppLayout
            title="What tables mean"
            actions={
                <Link href="/metrics" className={buttonVariants({ variant: 'outline' })}>
                    All metrics
                </Link>
            }
        >
            {error !== null && <ControlPlaneError error={error} />}
            <p className="max-w-prose text-sm text-muted-foreground">
                Metrics need to know what one row of a table is, on which day it counts and which tables it belongs to.
                You say it once for a table that you saved, and all its metrics use it.
            </p>
            {tables !== null && (
                <div className="overflow-x-auto rounded-md border">
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead>Table</TableHead>
                                <TableHead>What it means</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {listed.map((table) => (
                                <TableRow key={table.table}>
                                    <TableCell>
                                        <Link
                                            href={tablePath(table.table)}
                                            className="font-mono text-xs underline underline-offset-2"
                                        >
                                            {table.table}
                                        </Link>{' '}
                                        {!table.declared && <Badge variant="outline">Yours</Badge>}
                                    </TableCell>
                                    <TableCell className="whitespace-normal">
                                        <State table={table} />
                                    </TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </div>
            )}
        </AppLayout>
    );
}
