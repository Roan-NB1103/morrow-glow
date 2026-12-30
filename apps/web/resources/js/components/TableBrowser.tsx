import { type KeyboardEvent, useId, useState } from 'react';

import FirstLoad, { nothingBuilt } from '@/components/FirstLoad';
import { Button } from '@/components/ui/button';
import type { Table } from '@/lib/editor';
import { fullName, isBronze, written, writtenTable } from '@/lib/sqlText';
import { cn } from '@/lib/utils';

const ROW = 'data-row';
const FOCUS = 'outline-none focus-visible:ring-2 focus-visible:ring-ring';

// The arrow keys walk through the names of tables and columns; Tab reaches every button.
function walk(event: KeyboardEvent<HTMLElement>) {
    const rows = [...event.currentTarget.querySelectorAll<HTMLElement>(`[${ROW}]`)];
    const at = rows.indexOf(document.activeElement as HTMLElement);
    if (at < 0) return;
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: rows.length - 1 }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    rows[to]?.focus();
}

function Chevron({ open }: { open: boolean }) {
    return (
        <svg
            aria-hidden
            viewBox="0 0 12 12"
            className={cn('size-3 shrink-0 text-muted-foreground transition-transform', open && 'rotate-90')}
        >
            <path d="M4.5 2.5 8 6l-3.5 3.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
        </svg>
    );
}

function TableRow({
    table,
    open,
    shown,
    busy,
    onToggle,
    onInsert,
    onQuery,
    onDraft,
}: {
    table: Table;
    open: boolean;
    /** The columns to list; null while the table is not built. */
    shown: Table['columns'];
    busy: boolean;
    onToggle: () => void;
    onInsert: (sql: string) => void;
    onQuery: (table: Table) => void;
    onDraft: (table: Table) => void;
}) {
    const id = useId();
    const name = fullName(table);
    return (
        <li>
            <div className="group flex min-h-8 items-center rounded-md hover:bg-accent pointer-coarse:min-h-11">
                <button
                    type="button"
                    aria-expanded={open}
                    aria-controls={open ? id : undefined}
                    aria-label={`Columns of ${name}`}
                    onClick={onToggle}
                    className={cn('self-stretch rounded-md px-2', FOCUS)}
                >
                    <Chevron open={open} />
                </button>
                <button
                    type="button"
                    {...{ [ROW]: '' }}
                    title={`Write ${name} at the cursor`}
                    aria-label={`Write ${name} at the cursor`}
                    onClick={() => onInsert(writtenTable(table))}
                    onKeyDown={(e) => {
                        if ((e.key === 'ArrowRight' && !open) || (e.key === 'ArrowLeft' && open)) onToggle();
                    }}
                    className={cn('min-w-0 flex-1 self-stretch truncate rounded-md text-left font-mono text-xs', FOCUS)}
                >
                    {table.name}
                </button>
                <span className="flex shrink-0 items-center gap-1 pr-1 pl-2 text-[0.6875rem] text-muted-foreground">
                    {table.kind === 'saved' && (
                        <span className="rounded border border-foreground/20 px-1 leading-4 text-foreground">
                            yours
                        </span>
                    )}
                    {table.columns === null ? (
                        <span className="pr-1">not built</span>
                    ) : (
                        <Button
                            size="xs"
                            variant="outline"
                            disabled={busy}
                            aria-label={`Query ${name}`}
                            title={`Show the first rows of ${name} in a new query`}
                            onClick={() => onQuery(table)}
                            className="pointer-coarse:h-9 pointer-coarse:px-3 pointer-fine:not-focus-visible:not-group-hover:opacity-0"
                        >
                            Query
                        </Button>
                    )}
                </span>
            </div>
            {open && isBronze(table.schema) && !table.name.startsWith('mg_') && table.columns !== null && (
                <Button
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    aria-label={`New Silver table from ${name}`}
                    title="Write SQL that keeps the newest version of each row"
                    onClick={() => onDraft(table)}
                    className="my-1 ml-5"
                >
                    New Silver table
                </Button>
            )}
            {open && (
                <ul id={id} aria-label={`Columns of ${name}`} className="mb-1 ml-3.5 border-l pl-2">
                    {shown === null && (
                        <li className="px-2 py-1 text-xs text-muted-foreground">
                            {table.kind === 'source'
                                ? 'Not loaded yet: run the pipeline to see its columns.'
                                : 'Not built yet: its columns appear after the first run.'}
                        </li>
                    )}
                    {shown?.map((column) => (
                        <li key={column.name}>
                            <button
                                type="button"
                                {...{ [ROW]: '' }}
                                title={`Write ${column.name} at the cursor`}
                                onClick={() => onInsert(written(column.name))}
                                className={cn(
                                    'flex w-full items-baseline gap-2 rounded-md px-2 py-1 text-left hover:bg-accent pointer-coarse:py-2.5',
                                    FOCUS,
                                )}
                            >
                                <span className="min-w-0 flex-1 truncate font-mono text-xs">{column.name}</span>
                                <span className="max-w-[50%] shrink-0 truncate text-[0.6875rem] text-muted-foreground">
                                    {column.type.toLowerCase()}
                                </span>
                            </button>
                        </li>
                    ))}
                </ul>
            )}
        </li>
    );
}

// The tables that a query or a model can read, by schema, with their columns.
// The schemas and the tables keep the order of the list.
export default function TableBrowser({
    tables,
    error,
    busy,
    onInsert,
    onQuery,
    onDraft,
}: {
    /** null when the list could not be read; `error` says why. */
    tables: Table[] | null;
    error: string | null;
    busy: boolean;
    onInsert: (sql: string) => void;
    onQuery: (table: Table) => void;
    /** Drafts a Silver table from a Bronze one. */
    onDraft: (table: Table) => void;
}) {
    const [filter, setFilter] = useState('');
    const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
    const [closed, setClosed] = useState<ReadonlySet<string>>(new Set());
    const flip = (set: ReadonlySet<string>, key: string) => {
        const next = new Set(set);
        if (!next.delete(key)) next.add(key);
        return next;
    };

    const words = filter.trim().toLowerCase();
    // A table is found by its full name, else by its columns: then those are shown.
    const found = (tables ?? []).flatMap((table) => {
        const key = fullName(table);
        if (words === '' || key.toLowerCase().includes(words)) {
            return [{ table, key, open: open.has(key), shown: table.columns }];
        }
        const shown = (table.columns ?? []).filter((c) => c.name.toLowerCase().includes(words));
        return shown.length === 0 ? [] : [{ table, key, open: true, shown }];
    });
    const schemas = [...new Set(found.map(({ table }) => table.schema))];

    return (
        <div className="flex min-h-0 flex-1 flex-col gap-2">
            <p className="px-2 pt-1 text-xs text-muted-foreground">The data you can read, in all schemas.</p>
            {tables === null ? (
                <div role="alert" className="grid gap-1 rounded-md border border-destructive/40 p-3 text-xs">
                    <p className="font-medium">The list of tables could not be read.</p>
                    <p className="break-words text-muted-foreground">{error}</p>
                    <p className="text-muted-foreground">You can still write, run and save queries.</p>
                </div>
            ) : (
                <input
                    type="search"
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                    aria-label="Filter tables and columns"
                    placeholder="Filter tables and columns"
                    autoComplete="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    className="h-9 shrink-0 rounded-md border border-input bg-background px-3 text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:h-8 md:text-xs"
                />
            )}
            <p role="status" className={words !== '' && found.length === 0 ? 'px-2 text-xs' : 'sr-only'}>
                {words !== '' && (found.length === 0 ? 'No table or column has this name.' : `${found.length} tables`)}
            </p>
            {nothingBuilt(tables) && (
                <p className="rounded-md border px-2 py-1.5 text-xs text-muted-foreground">
                    <FirstLoad />
                </p>
            )}
            {tables?.length === 0 && <p className="px-2 text-xs text-muted-foreground">The project has no tables.</p>}
            {/* eslint-disable-next-line jsx-a11y/no-static-element-interactions -- the keys move the focus between its buttons */}
            <div
                onKeyDown={walk}
                className="-mx-1 grid min-h-0 grid-cols-1 content-start gap-3 overflow-y-auto px-1 pb-1"
            >
                {schemas.map((schema) => {
                    const rows = found.filter(({ table }) => table.schema === schema);
                    const shut = words === '' && closed.has(schema);
                    return (
                        <section key={schema} aria-label={`Schema ${schema}`}>
                            <h3>
                                <button
                                    type="button"
                                    aria-expanded={!shut}
                                    disabled={words !== ''}
                                    onClick={() => setClosed(flip(closed, schema))}
                                    className={cn(
                                        'flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs font-semibold',
                                        FOCUS,
                                    )}
                                >
                                    <Chevron open={!shut} />
                                    {schema}
                                    <span className="font-normal text-muted-foreground tabular-nums">
                                        {rows.length}
                                        <span className="sr-only"> tables</span>
                                    </span>
                                </button>
                            </h3>
                            {!shut && isBronze(schema) && (
                                <p className="px-2 pb-1.5 text-xs text-muted-foreground">
                                    Loaded rows with their history: one row can be here many times. For totals, read
                                    silver, or open a table here and make your own silver table from it.
                                </p>
                            )}
                            {!shut && (
                                <ul>
                                    {rows.map(({ table, key, ...row }) => (
                                        <TableRow
                                            key={key}
                                            table={table}
                                            {...row}
                                            busy={busy}
                                            onToggle={() => setOpen(flip(open, key))}
                                            onInsert={onInsert}
                                            onQuery={onQuery}
                                            onDraft={onDraft}
                                        />
                                    ))}
                                </ul>
                            )}
                        </section>
                    );
                })}
            </div>
        </div>
    );
}
