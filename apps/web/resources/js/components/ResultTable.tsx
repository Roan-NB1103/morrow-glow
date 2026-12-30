import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import type { QueryResult } from '@/lib/editor';
import { isNumber } from '@/lib/resultChart';
import { cn } from '@/lib/utils';

// A query's rows. Values are shown as they came: decimals keep their digits.
export default function ResultTable({ result }: { result: QueryResult }) {
    const numeric = result.columns.map(isNumber);
    return (
        <section
            aria-label="Rows of the result"
            tabIndex={0} // eslint-disable-line jsx-a11y/no-noninteractive-tabindex -- scrolls with the keyboard
            className="max-h-[28rem] overflow-auto rounded-md border [&_[data-slot=table-container]]:overflow-visible"
        >
            <Table>
                <TableHeader className="sticky top-0 z-10 bg-muted">
                    <TableRow>
                        <TableHead className="w-10 pl-3 text-right text-xs font-normal text-muted-foreground">
                            <span aria-hidden>#</span>
                            <span className="sr-only">Row</span>
                        </TableHead>
                        {result.columns.map((column, i) => (
                            <TableHead key={i} className={cn('h-12 px-3', numeric[i] && 'text-right')}>
                                {column.name}
                                <span className="block text-[0.6875rem] font-normal text-muted-foreground">
                                    {column.type.toLowerCase()}
                                </span>
                            </TableHead>
                        ))}
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {result.rows.map((row, n) => (
                        <TableRow key={n}>
                            <TableCell className="py-1.5 pl-3 text-right text-xs text-muted-foreground tabular-nums">
                                {n + 1}
                            </TableCell>
                            {row.map((value, i) => (
                                <TableCell
                                    key={i}
                                    title={String(value)}
                                    className={cn(
                                        'max-w-80 truncate px-3 py-1.5',
                                        numeric[i] && 'text-right tabular-nums',
                                    )}
                                >
                                    {value === null ? (
                                        <span className="text-muted-foreground italic">null</span>
                                    ) : (
                                        String(value)
                                    )}
                                </TableCell>
                            ))}
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
        </section>
    );
}
