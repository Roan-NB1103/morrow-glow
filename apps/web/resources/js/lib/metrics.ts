// A metric's chart (ADR-0025): what the person chose, kept in the page's
// address, and the Control Plane's answer made ready to draw and to read.
import { ApiError, call } from '@/lib/editor';

export type Grain = 'day' | 'week' | 'month';
export interface MetricData {
    from: string;
    through: string;
    /** The first and last day that is known to have all its rows; null when none is. */
    complete_from: string | null;
    complete_through: string | null;
}
export interface Unit {
    kind: 'currency' | 'count' | 'number';
    code?: string | null;
}
export interface Metric {
    name: string;
    label: string;
    description: string;
    category: string;
    custom: boolean;
    unit: Unit;
    table: string;
    date_column: string;
    grains: Grain[];
    dimensions: { name: string; label: string }[];
    data: MetricData | null;
    problem: string | null;
    warnings: { code: string; message: string }[];
}
export type Key = string | null;
export type Operator = 'any_of' | 'none_of';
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
}
const START: Chosen = { period: { last: 30 }, grain: 'day', by: null, filters: [], chart: 'line' }; // 30 days, ADR-0025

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

/** The choices in an address; what does not fit the metric is left out. */
export function readChosen(url: string, metric: Metric): Chosen {
    const query = new URLSearchParams(url.split('?')[1] ?? '');
    const by = metric.dimensions.find((d) => d.name === query.get('by'))?.name ?? null;
    const chart = CHARTS.find(([key]) => key === query.get('chart'))?.[0] ?? START.chart;
    return {
        period: readPeriod(query.get('period') ?? ''),
        grain: metric.grains.find((g) => g === query.get('grain')) ?? START.grain,
        by,
        filters: query.getAll('filter').flatMap((text) => readFilter(text, metric)),
        chart: chart === 'rank' && by === null ? START.chart : chart,
    };
}

export function address(metric: string, chosen: Chosen): string {
    const query = new URLSearchParams({ period: periodText(chosen.period), grain: chosen.grain });
    if (chosen.by !== null) query.set('by', chosen.by);
    for (const f of chosen.filters) query.append('filter', JSON.stringify([f.dimension, f.operator, ...f.values]));
    query.set('chart', chosen.chart);
    return `/metrics/explore/${metric}?${query}`;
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

/** An amount as its text says it: `Intl` takes a decimal text without rounding it to a double. */
export function formatValue(value: string | null, unit: Unit): string {
    if (value === null) return '—';
    const options: Intl.NumberFormatOptions =
        unit.kind === 'currency' && unit.code
            ? { style: 'currency', currency: unit.code }
            : { maximumFractionDigits: 6 }; // more than a person reads
    return new Intl.NumberFormat('en-US', options).format(value as Intl.StringNumericLiteral);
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
    [series: string]: string | number | boolean | null;
}

/** Colours of the drawn groups: a group keeps its colour while it is drawn, whatever its place. */
export function colorsOf(keys: Key[], before: ReadonlyMap<Key, number>): Map<Key, number> {
    const kept = new Map(keys.flatMap((key) => (before.has(key) ? [[key, before.get(key) as number] as const] : [])));
    const used = new Set(kept.values());
    const free = keys.map((_, i) => i + 1).filter((color) => !used.has(color));
    return new Map(keys.map((key) => [key, kept.get(key) ?? (free.shift() as number)]));
}

/** Every day, week or month from the first to the last with data; one without data is a gap, not a zero. */
export function pointsOf(result: Result, grain: Grain, grouped: boolean): Point[] {
    const entries = grouped ? result.points : result.line.map((p) => ({ ...p, group: 0 }));
    const whole = new Map(result.line.map((p) => [p.start, p.complete[0]]));
    const series = [...new Set(entries.map((p) => p.group))];
    const points = new Map<string, Point>();
    const last = result.line.at(-1)?.start;
    for (let start = result.line[0]?.start; last !== undefined && start <= last; start = nextStart(start, grain)) {
        // Days on which nothing was sold lie between days with data: they are complete.
        const empty = Object.fromEntries(series.map((group) => [`s${group}`, null]));
        points.set(start, { start, complete: whole.get(start) ?? true, ...empty });
    }
    for (const { start, group, values } of entries) {
        const point = points.get(start);
        if (point !== undefined && values[0] !== null) point[`s${group}`] = Number(values[0]);
    }
    return [...points.values()];
}

/** Why the first and last points are drawn differently. */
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
    return `Not complete, drawn ${chart === 'line' ? 'as open circles' : 'lighter'}: ${names}. ${known}`;
}
