import { Link, router, usePage } from '@inertiajs/react';
import { type FormEvent, type ReactNode, useId, useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import MetricFilters from '@/components/MetricFilters';
import { Badge } from '@/components/ui/badge';
import { Button, buttonVariants } from '@/components/ui/button';
import Waiting from '@/components/Waiting';
import { MODEL_NAME_MAX_CHARS } from '@/generated/defaults';
import AppLayout from '@/layouts/AppLayout';
import type { Column } from '@/lib/editor';
import {
    type Calculation,
    CALCULATIONS,
    type Filter,
    type Form,
    messageOf,
    type Metric,
    type MetricTable,
    saveMetric,
    tablePath,
} from '@/lib/metrics';

const FIELD =
    'h-9 w-full min-w-0 rounded-md border border-input bg-background px-2 text-base font-normal text-foreground outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm';
const LABEL_MAX_CHARS = 80; // as the Control Plane accepts it
const DESCRIPTION_MAX_CHARS = 500; // as the Control Plane accepts it
const NAME = /^[a-z][a-z0-9_]*$/;
/** Types that are added up exactly. */
const NUMBER = /^(TINYINT|SMALLINT|INTEGER|BIGINT|HUGEINT|DECIMAL\(\d+,\d+\))$/;
/** Calculations of a number, which has a unit. */
const OF_NUMBERS: Calculation[] = ['sum', 'average', 'smallest', 'largest'];
const IN_DEVELOPMENT: Calculation[] = ['average', 'ratio'];

/** A name from a label; empty when the label has no letter that a name can have. */
const nameFrom = (label: string) =>
    label
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '_')
        .replace(/^[0-9_]+|_+$/g, '')
        .slice(0, MODEL_NAME_MAX_CHARS);
/** Whether a table can have metrics: it is built, and somebody said on which day a row counts. */
const usable = (table: MetricTable) =>
    table.built && table.problem === null && table.meaning !== null && table.meaning.date_column !== null;

/** A named control; its help is read after its name, not as a part of it. */
function Field({
    label,
    help,
    children,
}: {
    label: string;
    help?: ReactNode;
    children: (control: { id: string; 'aria-describedby': string }) => ReactNode;
}) {
    const id = useId();
    return (
        <div className="grid min-w-0 content-start gap-1.5">
            <label htmlFor={id} className="font-medium">
                {label}
            </label>
            {children({ id, 'aria-describedby': `${id}-help` })}
            <span id={`${id}-help`} className="text-xs text-muted-foreground empty:hidden">
                {help}
            </span>
        </div>
    );
}

function Choose({
    label,
    help,
    value,
    options,
    onChange,
}: {
    label: string;
    help?: ReactNode;
    value: string;
    options: [string, string][];
    onChange: (value: string) => void;
}) {
    return (
        <Field label={label} help={help}>
            {(control) => (
                <select {...control} className={FIELD} value={value} onChange={(event) => onChange(event.target.value)}>
                    <option value="" disabled>
                        Choose one
                    </option>
                    {options.map(([key, text]) => (
                        <option key={key} value={key}>
                            {text}
                        </option>
                    ))}
                </select>
            )}
        </Field>
    );
}

/** The column that holds the currency, as far as its name says so. */
const currencyIn = (columns: Column[]) => columns.find((c) => c.type === 'VARCHAR' && /currency/.test(c.name))?.name;

function DefineForm({
    listed,
    tables,
    metric,
    asked,
}: {
    listed: Metric[];
    tables: MetricTable[];
    /** The one to change; null for a new one. */
    metric: Metric | null;
    /** The table that another page asks for. */
    asked: string | null;
}) {
    const start = metric?.form ?? null;
    const first = start?.table ?? (tables.some((t) => t.table === asked) ? asked : null);
    const [label, setLabel] = useState(start?.label ?? '');
    const [typedName, setTypedName] = useState<string | null>(metric?.name ?? null);
    const [description, setDescription] = useState(start?.description ?? '');
    const [tableName, setTableName] = useState(first ?? '');
    const [calculation, setCalculation] = useState<Calculation>(start?.calculation ?? 'sum');
    const [column, setColumn] = useState(start?.column ?? '');
    /** The column that holds the currency; empty for a plain number, null while nobody chose. */
    const [currency, setCurrency] = useState<string | null>(
        start === null || start.unit === null ? null : (start.unit.column ?? ''),
    );
    const [filters, setFilters] = useState<Filter[]>(
        start?.filters ?? tables.find((t) => t.table === first)?.filters ?? [],
    );
    const [parts, setParts] = useState(start?.parts ?? ['', '']);
    const [percent, setPercent] = useState(start?.unit?.kind === 'percentage');
    const [saving, setSaving] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);

    const table = tables.find((t) => t.table === tableName);
    const columns = table?.columns ?? [];
    const ratio = calculation === 'ratio';
    const numbers = OF_NUMBERS.includes(calculation);
    const wanted = numbers ? columns.filter((c) => NUMBER.test(c.type)) : columns;
    const chosen = wanted.find((c) => c.name === column);
    // Money without its currency would add up different ones: proposed, and shown before saving.
    const money = currency ?? (chosen?.type.startsWith('DECIMAL') ? (currencyIn(columns) ?? '') : '');
    const name = typedName ?? nameFrom(label);
    const taken = metric === null ? listed.find((m) => m.name === name) : undefined;
    const wrongName =
        name !== '' && !NAME.test(name)
            ? 'Start with a lower-case letter; use only lower-case letters, digits and _.'
            : taken !== undefined
              ? `There is already a metric ${name}. Choose another name${taken.custom ? ', or change that one on its page' : ''}.`
              : null;
    const partsListed = listed.filter((m) => m.countable && m.problem === null && m.name !== metric?.name);
    const chosenParts = parts.map((part) => partsListed.find((m) => m.name === part));
    const sameKind =
        chosenParts[0] !== undefined &&
        chosenParts[1] !== undefined &&
        (chosenParts[0].unit.kind === 'currency') === (chosenParts[1].unit.kind === 'currency');
    const complete = ratio
        ? chosenParts.every((part) => part !== undefined)
        : table !== undefined && usable(table) && (calculation === 'count' || chosen !== undefined);
    const ready = label.trim() !== '' && name !== '' && wrongName === null && complete && !saving;

    const submit = async (event: FormEvent) => {
        event.preventDefault();
        if (!ready) return;
        setSaving(true);
        setProblem(null);
        const form: Form = {
            label: label.trim(),
            description: description.trim(),
            table: ratio ? null : tableName,
            calculation,
            column: ratio || calculation === 'count' ? null : column,
            unit: ratio
                ? percent && sameKind
                    ? { kind: 'percentage' }
                    : null
                : numbers
                  ? money === ''
                      ? { kind: 'number' }
                      : { kind: 'currency', column: money }
                  : null,
            parts: ratio ? parts : null,
            filters: ratio ? [] : filters,
        };
        try {
            await saveMetric(name, { ...form, version: metric?.version ?? null });
            router.visit(`/metrics/explore/${name}`);
        } catch (e) {
            setProblem(messageOf(e));
            setSaving(false);
        }
    };
    const partOptions = partsListed.map((m): [string, string] => [m.name, m.label]);
    return (
        <form className="grid max-w-3xl grid-cols-1 gap-5 text-sm" noValidate onSubmit={(event) => void submit(event)}>
            <div className="grid gap-5 sm:grid-cols-2">
                <Field label="Label" help="What people read, in any language.">
                    {(control) => (
                        <input
                            {...control}
                            className={FIELD}
                            value={label}
                            maxLength={LABEL_MAX_CHARS}
                            autoComplete="off"
                            placeholder="Order amount"
                            onChange={(event) => setLabel(event.target.value)}
                        />
                    )}
                </Field>
                <Field
                    label="Name"
                    help={
                        wrongName !== null ? (
                            <span role="alert" className="text-destructive">
                                {wrongName}
                            </span>
                        ) : metric === null ? (
                            'For addresses and the API. It cannot be changed later.'
                        ) : (
                            'It cannot be changed.'
                        )
                    }
                >
                    {(control) => (
                        <input
                            {...control}
                            className={`${FIELD} font-mono disabled:opacity-60`}
                            value={name}
                            disabled={metric !== null}
                            maxLength={MODEL_NAME_MAX_CHARS}
                            autoComplete="off"
                            autoCapitalize="none"
                            spellCheck={false}
                            aria-invalid={wrongName !== null}
                            placeholder="order_amount"
                            onChange={(event) => setTypedName(event.target.value)}
                        />
                    )}
                </Field>
            </div>
            <Field label="Description (optional)">
                {(control) => (
                    <input
                        {...control}
                        className={FIELD}
                        value={description}
                        maxLength={DESCRIPTION_MAX_CHARS}
                        autoComplete="off"
                        onChange={(event) => setDescription(event.target.value)}
                    />
                )}
            </Field>
            <div className="grid gap-5 sm:grid-cols-2">
                <Choose
                    label="Calculation"
                    value={calculation}
                    options={CALCULATIONS}
                    onChange={(value) => setCalculation(value as Calculation)}
                    help={
                        IN_DEVELOPMENT.includes(calculation) && (
                            <>
                                <Badge variant="outline">In development</Badge> Averages and ratios work, and v0.2.0
                                reviews them.
                            </>
                        )
                    }
                />
                {!ratio && (
                    <Choose
                        label="Table"
                        value={tableName}
                        options={tables.map((t) => [
                            t.table,
                            usable(t) ? t.table : `${t.table} (${t.built ? 'not ready for metrics' : 'not built'})`,
                        ])}
                        onChange={(value) => {
                            setTableName(value);
                            setColumn('');
                            setCurrency(null);
                            setFilters(tables.find((t) => t.table === value)?.filters ?? []);
                        }}
                        help={table !== undefined && usable(table) && `A row counts on ${table.meaning?.date_column}.`}
                    />
                )}
            </div>
            {!ratio && table !== undefined && !usable(table) && (
                <p role="status" className="rounded-lg border p-3">
                    {!table.built ? (
                        <>{table.table} is not built yet. Run it first.</>
                    ) : table.declared ? (
                        <>{table.table} has no date, so it has no metrics of its own. Choose another table.</>
                    ) : (
                        <>
                            {table.problem ??
                                (table.meaning === null
                                    ? `First say what ${table.table} means: its row key and the day on which a row counts.`
                                    : `${table.table} has no date column yet, so it has no metrics.`)}{' '}
                            <Link href={tablePath(table.table)} className="font-medium underline underline-offset-2">
                                Say what it means
                            </Link>
                        </>
                    )}
                </p>
            )}
            {!ratio && calculation !== 'count' && table !== undefined && usable(table) && (
                <div className="grid gap-5 sm:grid-cols-2">
                    <Choose
                        label="Column"
                        value={chosen === undefined ? '' : column}
                        options={wanted.map((c) => [c.name, `${c.name} (${c.type})`])}
                        onChange={setColumn}
                        help={numbers && 'Whole numbers and decimals, which stay exact.'}
                    />
                    {numbers && (
                        <Field
                            label="Unit"
                            help={
                                money === '' &&
                                chosen?.type.startsWith('DECIMAL') &&
                                currencyIn(columns) !== undefined ? (
                                    <span className="text-warning">
                                        As a number, amounts in different currencies are added up without a warning.
                                    </span>
                                ) : (
                                    'An amount of money names the column that holds its currency.'
                                )
                            }
                        >
                            {(control) => (
                                <select
                                    {...control}
                                    className={FIELD}
                                    value={money}
                                    onChange={(event) => setCurrency(event.target.value)}
                                >
                                    <option value="">A number</option>
                                    {columns
                                        .filter((c) => c.type === 'VARCHAR')
                                        .map((c) => (
                                            <option key={c.name} value={c.name}>
                                                Money, currency in {c.name}
                                            </option>
                                        ))}
                                </select>
                            )}
                        </Field>
                    )}
                </div>
            )}
            {!ratio && table !== undefined && usable(table) && (
                <div className="grid gap-1.5">
                    <p className="font-medium">Only count these rows (optional)</p>
                    <MetricFilters
                        key={table.table}
                        dimensions={table.dimensions}
                        filters={filters}
                        onChange={setFilters}
                    />
                    {start === null && table.filters.length > 0 && (
                        <p className="text-xs text-muted-foreground">
                            The project&apos;s metrics on this table start with this filter too. You can take it out.
                        </p>
                    )}
                </div>
            )}
            {ratio && (
                <>
                    <div className="grid gap-5 sm:grid-cols-2">
                        {['Divide', 'By'].map((text, i) => (
                            <Choose
                                key={text}
                                label={text}
                                value={chosenParts[i] === undefined ? '' : parts[i]}
                                options={partOptions}
                                onChange={(value) => setParts(parts.map((part, at) => (at === i ? value : part)))}
                                help={
                                    chosenParts[i]?.table &&
                                    `Counts ${chosenParts[i].table} by ${chosenParts[i].date_column}.`
                                }
                            />
                        ))}
                    </div>
                    <p className="text-xs text-muted-foreground">
                        Sums and counts can be divided. Every total, day and group divides its own sums. When the two
                        come from different tables, only days that both have count.
                    </p>
                    <label className="flex items-center gap-2">
                        <input
                            type="checkbox"
                            checked={percent && sameKind}
                            disabled={!sameKind}
                            onChange={(event) => setPercent(event.target.checked)}
                        />
                        <span>
                            Show as a percentage{' '}
                            <span className="text-xs text-muted-foreground">
                                {sameKind ? '' : '(two amounts of money, or two counts)'}
                            </span>
                        </span>
                    </label>
                </>
            )}
            {problem !== null && (
                <p role="alert" className="break-words text-destructive">
                    Not saved: {problem}
                </p>
            )}
            {saving && <Waiting reason="pipeline" />}
            <div className="flex flex-wrap items-center gap-3">
                <Button type="submit" size="lg" disabled={!ready}>
                    {saving ? 'Saving…' : metric === null ? 'Save metric' : 'Save changes'}
                </Button>
                {metric !== null && (
                    <span className="text-xs text-muted-foreground">
                        This replaces the definition, also in ratios and saved charts that use it.
                    </span>
                )}
            </div>
        </form>
    );
}

// Defines a metric of one's own, without SQL (ADR-0025, decision 4).
export default function MetricDefine({
    metrics,
    tables,
    error,
    metric: name,
}: {
    metrics: { metrics: Metric[] } | null;
    tables: { tables: MetricTable[] } | null;
    error: string | null;
    metric: string | null;
}) {
    const { url } = usePage();
    const metric = metrics?.metrics.find((m) => m.name === name) ?? null;
    const own = name === null || metric?.custom === true;
    return (
        <AppLayout
            title={name === null ? 'Define a metric' : `Change ${metric?.label ?? name}`}
            actions={
                <Link href="/metrics" className={buttonVariants({ variant: 'outline' })}>
                    All metrics
                </Link>
            }
        >
            {error !== null && <ControlPlaneError error={error} />}
            {metrics !== null && !own && (
                <p className="text-sm text-muted-foreground">
                    This metric belongs to the project. It cannot be changed here.
                </p>
            )}
            {metrics !== null && tables !== null && own && (
                <DefineForm
                    key={metric?.version ?? 'new'}
                    listed={metrics.metrics}
                    tables={tables.tables}
                    metric={metric}
                    asked={new URLSearchParams(url.split('?')[1] ?? '').get('table')}
                />
            )}
        </AppLayout>
    );
}
