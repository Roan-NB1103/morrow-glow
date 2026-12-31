// A metric's chart (ADR-0025): what the person chose, kept in the page's
// address, and the Control Plane's answer made ready to draw and to read.
import { ApiError, call, type Column } from '@/lib/editor';

export type Grain = 'day' | 'week' | 'month';
export interface MetricData {
    from: string;
    through: string;
    /** The first and last day that is known to have all its rows; null when none is. */
    complete_from: string | null;
    complete_through: string | null;
}
export interface Unit {
    /** currency, count, number or percentage; one that is not known is shown as a number. */
    kind: string;
    code?: string | null;
}
export interface Metric {
    name: string;
    label: string;
    description: string;
    category: string;
    custom: boolean;
    unit: Unit;
    table: string | null;
    date_column: string | null;
    grains: Grain[];
    dimensions: { name: string; label: string }[];
    data: MetricData | null;
    problem: string | null;
    warnings: { code: string; message: string }[];
    /** in_development for people's averages and ratios. */
    stage: string | null;
    /** A sum or a count, which a ratio can use. */
    countable: boolean;
    /** Of a person's metric: goes with the next save, so that another tab's change is not lost. */
    version: string | null;
    form: Form | null;
}
export const inDevelopment = (metric: { stage: string | null }) => metric.stage === 'in_development';
export type Key = string | null;
export type Operator = 'any_of' | 'none_of';
export const OPERATORS: [Operator, string][] = [
    ['any_of', 'is any of'],
    ['none_of', 'is none of'],
];
export interface Filter {
    dimension: string;
    operator: Operator;
    values: Key[];
}
export interface Question {
    metrics: string[];
    dimensions: string[];
    grain: Grain;
    period: { start: string; end: string };
    filters: Filter[];
}
export interface Result {
    metrics: { name: string; unit: Unit; data: MetricData | null; warnings: Metric['warnings'] }[];
    period: { start: string; end: string };
    total: (string | null)[];
    line: { start: string; complete: boolean[]; values: (string | null)[] }[];
    groups: { keys: Key[]; labels: Key[]; values: (string | null)[] }[];
    points: { start: string; group: number; complete: boolean[]; values: (string | null)[] }[];
    groups_count: number;
    sql: string;
    elapsed_ms: number;
}

// --- What people save.

export type Calculation = 'sum' | 'average' | 'smallest' | 'largest' | 'count' | 'count_distinct' | 'ratio';
export const CALCULATIONS: [Calculation, string][] = [
    ['sum', 'Sum'],
    ['count', 'Number of rows'],
    ['count_distinct', 'Number of different values'],
    ['average', 'Average'],
    ['smallest', 'Smallest'],
    ['largest', 'Largest'],
    ['ratio', 'Ratio of two metrics'],
];
export interface Form {
    label: string;
    description: string;
    /** null for a ratio. */
    table: string | null;
    calculation: Calculation;
    column: string | null;
    unit: { kind: string; column?: string } | null;
    /** Of a ratio: the names of the dividend and the divisor. */
    parts: string[] | null;
    filters: Filter[];
}
export interface Meaning {
    /** The columns that identify one row. */
    key: string[];
    date_column: string | null;
    group_by: string[];
    links: { column: string; table: string }[];
}
export interface MetricTable {
    table: string;
    /** The project says what it means. */
    declared: boolean;
    description: string | null;
    built: boolean;
    meaning: Meaning | null;
    version: string | null;
    problem: string | null;
    columns: Column[];
    dimensions: { name: string; label: string }[];
    /** Those that a new metric starts with. */
    filters: Filter[];
}
export interface Proposal {
    rows: number;
    keys: string[];
    saved_key: string[] | null;
    dates: string[];
    group_by: string[];
    links: { column: string; table: string; unmatched: number }[];
}
export type SavedPeriod =
    | { kind: 'last'; days: number }
    | { kind: 'all' }
    | { kind: 'year'; year: number }
    | { kind: 'dates'; start: string; end: string };
export interface Settings {
    name: string;
    metric: string;
    grain: Grain;
    period: SavedPeriod;
    dimension: string | null;
    filters: Filter[];
    chart: Chart;
}
export interface SavedChart extends Settings {
    id: string;
    version: string;
    /** Why it cannot be drawn. */
    problem: string | null;
    definition_changed: boolean;
}
type Versioned<T> = T & { version: string | null };

export const tablePath = (table: string) => `/metrics/tables/${table.replace('.', '/')}`;
export const saveMeaning = (table: string, asked: Versioned<Meaning>) =>
    call<MetricTable>('PUT', tablePath(table), asked);
export const deleteMeaning = (table: string) => call<object>('DELETE', tablePath(table));
export const saveMetric = (name: string, asked: Versioned<Form>) =>
    call<Metric>('PUT', `/metrics/definitions/${name}`, asked);
export const deleteMetric = (name: string) => call<object>('DELETE', `/metrics/definitions/${name}`);
export const createChart = (asked: Settings) => call<SavedChart>('POST', '/metrics/charts', asked);
export const saveChart = (id: string, asked: Versioned<Settings>) =>
    call<SavedChart>('PUT', `/metrics/charts/${id}`, asked);
export const deleteChart = (id: string) => call<object>('DELETE', `/metrics/charts/${id}`);

/** What a person's metric counts, in words. */
export function formText(form: Form, listed: Metric[]): string[] {
    if (form.parts !== null) {
        const parts = form.parts.map((name) => listed.find((m) => m.name === name));
        const names = form.parts.map((name, i) => parts[i]?.label ?? name);
        return [
            `${names[0]} ÷ ${names[1]}`,
            ...parts.flatMap((m) => (m?.table ? [`${m.label} counts ${m.table} by ${m.date_column}.`] : [])),
        ];
    }
    const calculation = CALCULATIONS.find(([key]) => key === form.calculation)?.[1] ?? form.calculation;
    const what = form.column === null ? calculation : `${calculation}: ${form.column}`;
    return [
        `${what} in ${form.table}`,
        ...form.filters.map((f) => {
            const operator = OPERATORS.find(([key]) => key === f.operator)?.[1];
            return `Only rows where ${f.dimension} ${operator} ${f.values.map((v) => v ?? 'no value').join(', ')}.`;
        }),
    ];
}

export interface Value {
    key: Key;
    label: Key;
}

export const queryMetric = (asked: Question, signal: AbortSignal) =>
    call<Result>('POST', '/metrics/query', asked, signal);
export const dimensionValues = (dimension: string) =>
    call<{ values: Value[]; truncated: boolean }>('GET', `/metrics/values?dimension=${encodeURIComponent(dimension)}`);
export const messageOf = (e: unknown) => (e instanceof ApiError ? e.message : String(e));

// --- Days, as text like 2026-01-31, counted in UTC so that no clock change moves them.

const DAY_MS = 86_400_000; // 24 h
const WEEK_DAYS = 7;
const YEAR = /^[1-9]\d{3}$/; // YYYY; one that is being typed starts with zeros
const DAY = /^[1-9]\d{3}-\d\d-\d\d$/; // YYYY-MM-DD

const toMs = (day: string) => Date.parse(`${day}T00:00:00Z`);
const toDay = (ms: number) => new Date(ms).toISOString().slice(0, 10); // the date of an ISO 8601 time
export const isDay = (text: string) => DAY.test(text) && !Number.isNaN(toMs(text)) && toDay(toMs(text)) === text;
export const addDays = (day: string, count: number) => toDay(toMs(day) + count * DAY_MS);
export const daysIn = (start: string, end: string) => Math.round((toMs(end) - toMs(start)) / DAY_MS) + 1;

const dateFormat = (options: Intl.DateTimeFormatOptions) => {
    const format = new Intl.DateTimeFormat('en-GB', { ...options, timeZone: 'UTC' });
    return (day: string) => format.format(toMs(day));
};
export const longDay = dateFormat({ day: 'numeric', month: 'short', year: 'numeric' });
const shortDay = dateFormat({ day: 'numeric', month: 'short' });
const longMonth = dateFormat({ month: 'long', year: 'numeric' });
const shortMonth = dateFormat({ month: 'short', year: 'numeric' });

export const pointName = (start: string, grain: Grain) =>
    grain === 'month' ? longMonth(start) : grain === 'week' ? `Week of ${longDay(start)}` : longDay(start);
export const pointMark = (start: string, grain: Grain) => (grain === 'month' ? shortMonth : shortDay)(start);

function startOf(day: string, grain: Grain): string {
    if (grain === 'month') return `${day.slice(0, -2)}01`; // DD, the month's first day
    return grain === 'week' ? addDays(day, -((new Date(toMs(day)).getUTCDay() + WEEK_DAYS - 1) % WEEK_DAYS)) : day;
}
function nextStart(start: string, grain: Grain): string {
    if (grain === 'month') {
        const date = new Date(toMs(start));
        return toDay(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 1));
    }
    return addDays(start, grain === 'week' ? WEEK_DAYS : 1);
}

// --- What the person chose.

/** The last N days, a year, all days, or own dates. */
export type Period = { last: number } | { year: string } | 'all' | { start: string; end: string };
export const LAST_DAYS = [7, 30, 90]; // days
export type Chart = 'line' | 'bar' | 'rank' | 'table';
export const CHARTS: [Chart, string][] = [
    ['line', 'Line'],
    ['bar', 'Bar'],
    ['rank', 'Rank'],
    ['table', 'Table'],
];
export interface Chosen {
    period: Period;
    grain: Grain;
    /** The dimension to group by. */
    by: string | null;
    filters: Filter[];
    chart: Chart;
    /** Filters in the address that do not fit the metric, as they stand there. Without them the
     * numbers would be bigger and look right, so nothing is asked until the person takes them out. */
    lost: string[];
}
const START: Chosen = { period: { last: 30 }, grain: 'day', by: null, filters: [], chart: 'line', lost: [] }; // 30 days, ADR-0025

export function periodText(period: Period): string {
    if (period === 'all') return 'all';
    if ('last' in period) return `last${period.last}`;
    return 'year' in period ? period.year : `${period.start}..${period.end}`;
}
export function readPeriod(text: string): Period {
    if (text === 'all') return 'all';
    const last = LAST_DAYS.find((days) => text === `last${days}`);
    if (last !== undefined) return { last };
    if (YEAR.test(text)) return { year: text };
    const [start, end, more] = text.split('..');
    return more === undefined && end !== undefined && isDay(start) && isDay(end) && start <= end
        ? { start, end }
        : START.period;
}

function readFilter(text: string, metric: Metric): Filter[] {
    let read: unknown;
    try {
        read = JSON.parse(text);
    } catch {
        return [];
    }
    if (!Array.isArray(read)) return [];
    const [dimension, operator, ...values] = read as unknown[];
    const known = metric.dimensions.some((d) => d.name === dimension);
    const valid = values.length > 0 && values.every((v) => v === null || typeof v === 'string');
    if (!known || !valid || (operator !== 'any_of' && operator !== 'none_of')) return [];
    return [{ dimension: dimension as string, operator, values: values as Key[] }];
}

/** The choices in an address. */
export function readChosen(url: string, metric: Metric): Chosen {
    const query = new URLSearchParams(url.split('?')[1] ?? '');
    const by = metric.dimensions.find((d) => d.name === query.get('by'))?.name ?? null;
    const read = query.getAll('filter').map((text) => ({ text, found: readFilter(text, metric) }));
    const chart = CHARTS.find(([key]) => key === query.get('chart'))?.[0] ?? START.chart;
    return {
        period: readPeriod(query.get('period') ?? ''),
        grain: metric.grains.find((g) => g === query.get('grain')) ?? START.grain,
        by,
        filters: read.flatMap(({ found }) => found),
        lost: read.filter(({ found }) => found.length === 0).map(({ text }) => text),
        chart: chart === 'rank' && by === null ? START.chart : chart,
    };
}

function choices(chosen: Chosen): string {
    const query = new URLSearchParams({ period: periodText(chosen.period), grain: chosen.grain });
    if (chosen.by !== null) query.set('by', chosen.by);
    for (const f of chosen.filters) query.append('filter', JSON.stringify([f.dimension, f.operator, ...f.values]));
    for (const text of chosen.lost) query.append('filter', text);
    query.set('chart', chosen.chart);
    return query.toString();
}
export const address = (metric: string, chosen: Chosen) => `/metrics/explore/${metric}?${choices(chosen)}`;
/** A saved chart with other choices than the saved ones, not saved yet. */
export const chartAddress = (id: string, metric: string, chosen: Chosen) =>
    `/metrics/charts/${id}?metric=${metric}&${choices(chosen)}`;

/** The choices of a saved chart. What does not exist any more is in `lost`. */
export function chosenOf(saved: Settings, metric: Metric): Chosen {
    const { period } = saved;
    const read = choices({
        period:
            period.kind === 'last'
                ? { last: period.days }
                : period.kind === 'year'
                  ? { year: String(period.year) }
                  : period.kind === 'dates'
                    ? { start: period.start, end: period.end }
                    : 'all',
        grain: saved.grain,
        by: saved.dimension,
        filters: saved.filters,
        chart: saved.chart,
        lost: [],
    });
    const chosen = readChosen(`?${read}`, metric);
    const gone = saved.dimension !== null && chosen.by === null;
    return gone ? { ...chosen, lost: [`Group by ${saved.dimension}`, ...chosen.lost] } : chosen;
}
export function settingsOf(name: string, metric: string, chosen: Chosen): Settings {
    const { period } = chosen;
    return {
        name,
        metric,
        grain: chosen.grain,
        period:
            period === 'all'
                ? { kind: 'all' }
                : 'last' in period
                  ? { kind: 'last', days: period.last }
                  : 'year' in period
                    ? { kind: 'year', year: Number(period.year) }
                    : { kind: 'dates', ...period },
        dimension: chosen.by,
        filters: chosen.filters,
        chart: chosen.chart,
    };
}
/** Whether the period of a saved chart moves with the data. */
export function periodNote(period: Period, data: MetricData): string {
    const { start, end } = datesOf(period, data);
    const today = `${longDay(start)} to ${longDay(end)}`;
    if (period === 'all') return `All data, and it grows with the data. Today: ${today}.`;
    if ('last' in period) return `The last ${period.last} complete days, and they move with the data. Today: ${today}.`;
    return `${today}. This stays as it is.`;
}

/** "Last" counts back from the last complete day, never from today or a day that is cut off. */
const lastDay = (data: MetricData) => data.complete_through ?? data.through;

export function datesOf(period: Period, data: MetricData): { start: string; end: string } {
    if (period === 'all') return { start: data.from, end: data.through };
    if ('last' in period) return { start: addDays(lastDay(data), 1 - period.last), end: lastDay(data) };
    if (!('year' in period)) return period;
    return { start: `${period.year}-01-01`, end: `${period.year}-12-31` }; // the year's first and last day
}
export function yearsOf(data: MetricData): string[] {
    const [first, last] = [data.from, data.through].map((day) => Number(day.slice(0, 4))); // YYYY
    return Array.from({ length: last - first + 1 }, (_, i) => String(last - i));
}
/** The period of the same length before (-1) or after (1). */
export function stepped(period: Period, data: MetricData, step: -1 | 1): Period {
    if (period !== 'all' && 'year' in period) return { year: String(Number(period.year) + step) };
    const { start, end } = datesOf(period, data);
    const days = step * daysIn(start, end);
    return { start: addDays(start, days), end: addDays(end, days) };
}

export function questionOf(metric: Metric, chosen: Chosen, data: MetricData): Question {
    return {
        metrics: [metric.name],
        dimensions: chosen.by === null ? [] : [chosen.by],
        grain: chosen.grain,
        period: datesOf(chosen.period, data),
        filters: chosen.filters,
    };
}

// --- The answer, to draw and to read.

/** A smaller amount would read as 0.00. */
const SMALLEST_SHOWN = 0.005;
/** An amount as its text says it: `Intl` takes a decimal text without rounding it to a double. */
export function formatValue(value: string | null, unit: Unit): string {
    if (value === null) return '—';
    const digits = { maximumFractionDigits: 6 }; // more than a person reads
    const tiny = Number(value) !== 0 && Math.abs(Number(value)) < SMALLEST_SHOWN;
    const options: Intl.NumberFormatOptions =
        unit.kind === 'percentage'
            ? { style: 'percent', maximumFractionDigits: tiny ? 4 : 2 } // of a fraction with six places
            : unit.kind === 'currency' && unit.code
              ? { style: 'currency', currency: unit.code, ...(tiny && digits) }
              : digits;
    try {
        return new Intl.NumberFormat('en-US', options).format(value as Intl.StringNumericLiteral);
    } catch {
        return `${value} ${unit.code}`; // a code that is not one of ISO 4217
    }
}

/** The names of groups or values: equal ones show their key too. */
export function namesOf(values: Value[]): string[] {
    const count = new Map<Key, number>();
    for (const { label } of values) count.set(label, (count.get(label) ?? 0) + 1);
    return values.map(({ key, label }) => {
        if (key === null) return 'No value';
        const name = label ?? key;
        return (count.get(label) ?? 0) > 1 && name !== key ? `${name} (${key})` : name;
    });
}
export const groupNames = (result: Result) =>
    namesOf(result.groups.map((g) => ({ key: g.keys[0], label: g.labels[0] })));

export interface Series {
    /** Safe in CSS. */
    id: string;
    name: string;
    /** Place in the palette, from 1. */
    color: number;
}
export interface Point {
    start: string;
    complete: boolean;
    /** The values as texts, exact. */
    texts: Record<string, string>;
    [series: string]: string | number | boolean | null | Record<string, string>;
}

/** Colours of the drawn groups: a group keeps its colour while it is drawn, whatever its place. */
export function colorsOf(keys: Key[], before: ReadonlyMap<Key, number>): Map<Key, number> {
    const kept = new Map(keys.flatMap((key) => (before.has(key) ? [[key, before.get(key) as number] as const] : [])));
    const used = new Set(kept.values());
    const free = keys.map((_, i) => i + 1).filter((color) => !used.has(color));
    return new Map(keys.map((key) => [key, kept.get(key) ?? (free.shift() as number)]));
}

/** Every day, week or month of the period in which the table has data; one without a value is a gap, not a zero. */
export function pointsOf(result: Result, grain: Grain, grouped: boolean): Point[] {
    const { period, line } = result;
    const data = result.metrics[0].data;
    const entries = grouped ? result.points : line.map((p) => ({ ...p, group: 0 }));
    const empty = Object.fromEntries(entries.map((p) => [`s${p.group}`, null]));
    const latest = (a: string, b: string | null | undefined) => (b && b > a ? b : a);
    const earliest = (a: string, b: string | null | undefined) => (b && b < a ? b : a);
    const end = earliest(period.end, data?.through);
    const points = new Map<string, Point>();
    for (let start = startOf(latest(period.start, data?.from), grain); start <= end; start = nextStart(start, grain)) {
        const complete =
            !!data?.complete_from &&
            !!data.complete_through &&
            start >= latest(period.start, data.complete_from) &&
            addDays(nextStart(start, grain), -1) <= earliest(period.end, data.complete_through);
        points.set(start, { start, complete, texts: {}, ...empty });
    }
    for (const { start, group, values } of entries) {
        const point = points.get(start);
        if (point === undefined || values[0] === null) continue;
        point[`s${group}`] = Number(values[0]);
        point.texts[`s${group}`] = values[0];
    }
    return [...points.values()];
}

/** Which points are not complete, and why. */
export function incompleteNote(result: Result, grain: Grain, chart: Chart): string | null {
    const cut = result.line.filter((p) => !p.complete[0]).map((p) => p.start);
    if (cut.length === 0) return null;
    const data = result.metrics[0].data;
    const known =
        data?.complete_from && data.complete_through
            ? `The data is complete from ${longDay(data.complete_from)} to ${longDay(data.complete_through)}, and the period is ${longDay(result.period.start)} to ${longDay(result.period.end)}.`
            : 'No day is known to have all its data.';
    const names =
        cut.length > 2 ? `${cut.length} ${grain}s` : cut.map((start) => pointName(start, grain)).join(' and '); // two are named
    const drawn = { line: ', drawn as open circles', bar: ', drawn lighter', rank: ' but counted', table: '' }[chart];
    return `Not complete${drawn}: ${names}. ${known}`;
}
