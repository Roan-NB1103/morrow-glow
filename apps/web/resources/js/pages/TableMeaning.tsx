import { Link, router } from '@inertiajs/react';
import { type FormEvent, useState } from 'react';

import ConfirmDelete from '@/components/ConfirmDelete';
import ControlPlaneError from '@/components/ControlPlaneError';
import { Button, buttonVariants } from '@/components/ui/button';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import Waiting from '@/components/Waiting';
import AppLayout from '@/layouts/AppLayout';
import {
    deleteMeaning,
    type Meaning,
    messageOf,
    type Metric,
    type MetricTable,
    type Proposal,
    type SavedChart,
    saveMeaning,
} from '@/lib/metrics';

const FIELD = 'h-8 min-w-0 rounded-md border bg-background px-2 text-sm text-foreground';

/** What the form starts with: what was saved, or the little that is safe to propose. */
function startOf(table: MetricTable, proposal: Proposal | null): Meaning {
    if (table.meaning !== null) return table.meaning;
    const dates = proposal?.dates ?? [];
    return {
        key: proposal?.saved_key ?? [],
        date_column: dates.length === 1 ? dates[0] : null,
        group_by: [],
        links: [],
    };
}

function MeaningForm({ table, proposal, using }: { table: MetricTable; proposal: Proposal; using: string[] }) {
    const start = startOf(table, proposal);
    const [key, setKey] = useState(start.key);
    const [date, setDate] = useState(start.date_column);
    const [groups, setGroups] = useState(start.group_by);
    const [links, setLinks] = useState(start.links);
    const [saving, setSaving] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);

    const toggle = (list: string[], name: string) =>
        list.includes(name) ? list.filter((other) => other !== name) : [...list, name];
    const setLink = (column: string, to: string) =>
        setLinks([...links.filter((l) => l.column !== column), ...(to === '' ? [] : [{ column, table: to }])]);
    const linkOptions = (column: string) => {
        const proposed = proposal.links.filter((l) => l.column === column);
        // Saved, but not suggested by the data any more: some rows are not found there.
        const saved = links.find((l) => l.column === column && !proposed.some((p) => p.table === l.table));
        return [...proposed, ...(saved ? [{ ...saved, unmatched: null }] : [])];
    };
    const submit = async (event: FormEvent) => {
        event.preventDefault();
        setSaving(true);
        setProblem(null);
        try {
            const asked = { key, date_column: date, group_by: groups, links, version: table.version };
            await saveMeaning(table.table, asked);
            router.visit(
                table.meaning === null && date !== null ? `/metrics/define?table=${table.table}` : '/metrics/tables',
            );
        } catch (e) {
            setProblem(messageOf(e));
            setSaving(false);
        }
    };
    return (
        <form className="grid max-w-4xl grid-cols-1 gap-5 text-sm" onSubmit={(event) => void submit(event)}>
            <label className="grid justify-items-start gap-1.5 font-medium">
                On which day does a row count?
                <select
                    className={`${FIELD} font-normal`}
                    value={date ?? ''}
                    onChange={(event) => setDate(event.target.value === '' ? null : event.target.value)}
                >
                    <option value="">No date: other tables can link to this one, but it has no metrics</option>
                    {proposal.dates.map((name) => (
                        <option key={name} value={name}>
                            {name}
                        </option>
                    ))}
                </select>
                {proposal.dates.length === 0 && (
                    <span className="text-xs font-normal text-muted-foreground">
                        This table has no column of type DATE. For metrics, add one to its SQL, for example with
                        local_date(), and run it again.
                    </span>
                )}
            </label>
            <fieldset className="grid min-w-0 gap-2">
                <legend className="mb-1.5 font-medium">What are the columns?</legend>
                <p className="max-w-prose text-xs text-muted-foreground">
                    Row key: the column, or the columns together, that tell one row from every other; leave it empty if
                    there are none. Group by: what the metrics can be split and filtered by. Belongs to: the column
                    holds the key of that table, so its columns can be used too.
                </p>
                <div className="overflow-x-auto rounded-md border">
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead>Column</TableHead>
                                <TableHead>Row key</TableHead>
                                <TableHead>Group by</TableHead>
                                <TableHead>Belongs to</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {table.columns.map(({ name, type }) => {
                                const options = linkOptions(name);
                                return (
                                    <TableRow key={name}>
                                        <TableCell>
                                            <span className="font-mono text-xs">{name}</span>{' '}
                                            <span className="text-xs text-muted-foreground">{type}</span>
                                        </TableCell>
                                        <TableCell>
                                            <label className="flex min-h-6 items-center gap-2">
                                                <input
                                                    type="checkbox"
                                                    aria-label={`${name} is part of the row key`}
                                                    checked={key.includes(name)}
                                                    onChange={() => setKey(toggle(key, name))}
                                                />
                                                {proposal.keys.includes(name) && (
                                                    <span className="text-xs text-muted-foreground">unique now</span>
                                                )}
                                            </label>
                                        </TableCell>
                                        <TableCell>
                                            {(proposal.group_by.includes(name) || groups.includes(name)) && (
                                                <input
                                                    type="checkbox"
                                                    className="block"
                                                    aria-label={`Group by ${name}`}
                                                    checked={groups.includes(name)}
                                                    onChange={() => setGroups(toggle(groups, name))}
                                                />
                                            )}
                                        </TableCell>
                                        <TableCell>
                                            {options.length > 0 && (
                                                <select
                                                    aria-label={`${name} belongs to`}
                                                    className={FIELD}
                                                    value={links.find((l) => l.column === name)?.table ?? ''}
                                                    onChange={(event) => setLink(name, event.target.value)}
                                                >
                                                    <option value="">—</option>
                                                    {options.map((o) => (
                                                        <option key={o.table} value={o.table}>
                                                            {o.table}
                                                            {o.unmatched !== 0 &&
                                                                ` (${o.unmatched ?? 'some'} rows not found there)`}
                                                        </option>
                                                    ))}
                                                </select>
                                            )}
                                        </TableCell>
                                    </TableRow>
                                );
                            })}
                        </TableBody>
                    </Table>
                </div>
            </fieldset>
            {using.length > 0 && (
                <p className="text-warning">These use this table, and their numbers follow it: {using.join(', ')}.</p>
            )}
            {problem !== null && (
                <p role="alert" className="break-words text-destructive">
                    Not saved: {problem}
                </p>
            )}
            {saving && <Waiting reason="pipeline" />}
            <div>
                <Button type="submit" size="lg" disabled={saving}>
                    {saving ? 'Saving…' : 'Save'}
                </Button>
            </div>
        </form>
    );
}

/** What follows the table: people's metrics on it or by its columns, their ratios, and the charts of these. */
function usersOf(table: string, metrics: Metric[], charts: SavedChart[]): string[] {
    const own = metrics.filter((m) => m.custom);
    const direct = own.filter(
        (m) => m.form?.table === table || m.dimensions.some((d) => d.name.startsWith(`${table}.`)),
    );
    const names = new Set(direct.map((m) => m.name));
    const users = own.filter((m) => names.has(m.name) || m.form?.parts?.some((part) => names.has(part)));
    const drawn = charts.filter((c) => users.some((m) => m.name === c.metric));
    return [...users.map((m) => m.label), ...drawn.map((c) => `the chart ${c.name}`)];
}

function Declared({ meaning }: { meaning: Meaning }) {
    const rows: [string, string][] = [
        ['Row key', meaning.key.join(', ') || 'None'],
        ['Counts on', meaning.date_column ?? 'No date'],
        ['Group by', meaning.group_by.join(', ') || 'None'],
        ['Belongs to', meaning.links.map((l) => `${l.table} (${l.column})`).join(', ') || 'None'],
    ];
    return (
        <>
            <p className="text-sm text-muted-foreground">
                The project says what this table means, so it cannot be changed here. You can define metrics on it.
            </p>
            <dl className="grid max-w-3xl grid-cols-[8rem_1fr] gap-x-3 gap-y-2 text-sm">
                {rows.map(([name, text]) => (
                    <div key={name} className="contents">
                        <dt className="text-muted-foreground">{name}</dt>
                        <dd className="break-words">{text}</dd>
                    </div>
                ))}
            </dl>
        </>
    );
}

// What one table means (ADR-0025, decision 4). The data's suggestions are shown and never assumed.
export default function TableMeaning({
    tables,
    error,
    table: name,
    proposal,
    metrics,
    charts,
}: {
    tables: { tables: MetricTable[] } | null;
    error: string | null;
    table: string;
    proposal: Proposal | null;
    metrics: { metrics: Metric[] } | null;
    charts: { charts: SavedChart[] } | null;
}) {
    const [deleting, setDeleting] = useState(false);
    const table = tables?.tables.find((t) => t.table === name);
    const using = usersOf(name, metrics?.metrics ?? [], charts?.charts ?? []);
    return (
        <AppLayout
            title={`What ${name} means`}
            actions={
                <span className="flex flex-wrap gap-2">
                    {table?.declared === false && table.meaning !== null && (
                        <Button variant="outline" onClick={() => setDeleting(true)}>
                            Take back
                        </Button>
                    )}
                    <Link href="/metrics/tables" className={buttonVariants({ variant: 'outline' })}>
                        All tables
                    </Link>
                </span>
            }
        >
            {error !== null && <ControlPlaneError error={error} />}
            {table?.problem && (
                <p role="alert" className="text-sm text-destructive">
                    {table.problem}
                </p>
            )}
            {table !== undefined && !table.built && (
                <p className="text-sm text-muted-foreground">
                    This table is not built yet: run it in the{' '}
                    <Link href="/editor" className="underline underline-offset-2">
                        Model editor
                    </Link>{' '}
                    page or with a pipeline first.
                </p>
            )}
            {table?.declared && table.meaning !== null && <Declared meaning={table.meaning} />}
            {table !== undefined && proposal !== null && (
                <MeaningForm key={table.version ?? 'new'} table={table} proposal={proposal} using={using} />
            )}
            {deleting && (
                <ConfirmDelete
                    title={`Take back what ${name} means?`}
                    remove={() => deleteMeaning(name)}
                    onDone={() => router.visit('/metrics/tables')}
                    onClose={() => setDeleting(false)}
                >
                    The table and its data stay. It is refused while a metric or another table&apos;s link needs it.
                </ConfirmDelete>
            )}
        </AppLayout>
    );
}
