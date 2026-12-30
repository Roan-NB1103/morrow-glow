import { Button } from '@/components/ui/button';
import type { RowCheck } from '@/lib/editor';

const number = (n: number) => n.toLocaleString('en-US');

// What the last save of an own Silver table found: its rows beside those of
// the Bronze table that it reads. A warning can be meant, so it stops nothing.
export default function RowsCheck({
    check,
    keyColumns,
    source,
    other,
    onKey,
    onCompare,
}: {
    check: RowCheck;
    keyColumns: string[];
    /** Full name of the Bronze table. */
    source: string;
    /** Full name of the project's Silver table of the same data. */
    other: string | null;
    /** null while the key cannot be changed. */
    onKey: (() => void) | null;
    /** null while the table is not built. */
    onCompare: (() => void) | null;
}) {
    const { warnings, not_compared: skipped, row_column: row } = check;
    return (
        <section
            aria-label="Rows"
            className={`grid grid-cols-1 gap-3 rounded-lg border px-4 py-3 text-sm ${warnings.length > 0 ? 'border-warning/50 bg-warning/8' : 'bg-card'}`}
        >
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                <p className="min-w-0 flex-1 basis-64 break-words">
                    One row for each <span className="font-mono text-xs">{keyColumns.join(', ')}</span>:{' '}
                    {number(check.rows)} {check.rows === 1 ? 'row' : 'rows'}
                    {row !== null && check.row_column_distinct !== null && (
                        <>
                            {' '}
                            for {number(check.row_column_distinct)} different{' '}
                            <span className="font-mono text-xs">{row}</span>
                        </>
                    )}
                    . <span className="font-mono text-xs">{source}</span> has {number(check.bronze_rows)}.
                </p>
                <span className="flex flex-wrap gap-2">
                    <Button size="sm" variant="outline" disabled={onKey === null} onClick={() => onKey?.()}>
                        Change the key
                    </Button>
                    {other !== null && (
                        <Button
                            size="sm"
                            variant="outline"
                            disabled={onCompare === null}
                            title={onCompare === null ? 'Run this model first: its table is not built yet' : undefined}
                            onClick={() => onCompare?.()}
                        >
                            Compare with {other}
                        </Button>
                    )}
                </span>
            </div>
            {warnings.length > 0 && (
                <div className="grid grid-cols-1 gap-1">
                    <p className="font-medium">Check whether this is what you mean</p>
                    <ul className="grid list-disc grid-cols-1 gap-1 pl-5">
                        {warnings.map((w) => (
                            <li key={w.code} className="break-words text-muted-foreground">
                                {w.message}
                            </li>
                        ))}
                    </ul>
                </div>
            )}
            {skipped.length > 0 && (
                <p className="text-xs break-words text-muted-foreground">
                    Not compared with bronze, because the SQL makes or changes them:{' '}
                    <span className="font-mono">{skipped.join(', ')}</span>
                </p>
            )}
        </section>
    );
}
