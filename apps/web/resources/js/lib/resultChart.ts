// What a query result's chart shows: a first choice of columns by their
// types, and the rows reshaped for it.
import type { Cell, Column, QueryResult } from '@/lib/editor';

/** Series one chart draws: the palette's colours that stay apart for colour-blind readers. */
export const MAX_SERIES = 6;
/** Groups of bars one chart draws; more leave no room for a bar on a laptop's width. */
export const MAX_GROUPS = 60;

export interface Choice {
    kind: 'line' | 'bar';
    x: number;
    y: number;
    series: number | null;
}
export interface Point {
    x: number | string;
    label: string;
    [series: string]: number | string;
}
export interface ChartData {
    points: Point[];
    /** The series in colour order; `key` is safe in CSS, `name` is data. */
    series: { key: string; name: string }[];
    /** The x axis is a scale (time or number), not a list of names. */
    scale: 'time' | 'number' | 'names';
    seriesTotal: number;
    groupsTotal: number;
    added: boolean;
    skipped: number;
}

const NUMBER = /^(U?(TINY|SMALL|BIG|HUGE)INT|U?INTEGER|FLOAT|DOUBLE|DECIMAL)/;
const TIME = /^(DATE|TIMESTAMP)/;
const ID = /(^|_)(id|key|number)$/i;

export const isNumber = (c: Column) => NUMBER.test(c.type);
const isTime = (c: Column) => TIME.test(c.type);

/** Milliseconds of a date or timestamp as the editor service writes it; one without a zone is UTC. */
function toTime(value: Cell): number {
    const text = String(value);
    return Date.parse(text.includes('T') && !/(Z|[+-]\d\d:\d\d)$/.test(text) ? `${text}Z` : text);
}

const text = (value: Cell) => (value === null ? 'null' : String(value));

/** The columns to draw first, or null when no column holds numbers. */
export function firstChoice({ columns, rows }: QueryResult): Choice | null {
    const all = columns.map((_, i) => i);
    const numbers = all.filter((i) => isNumber(columns[i]));
    const measures = numbers.filter((i) => !ID.test(columns[i].name));
    const time = all.find((i) => isTime(columns[i]));
    const name = all.find((i) => !isNumber(columns[i]) && !isTime(columns[i]));
    const x = time ?? name ?? (numbers.length > 1 ? (numbers.find((i) => !measures.includes(i)) ?? numbers[0]) : null);
    const y = measures.find((i) => i !== x) ?? numbers.find((i) => i !== x);
    if (y === undefined || x === null) return null;
    const distinct = (i: number) => new Set(rows.map((r) => r[i])).size;
    // Several rows for one x: a column with a few values tells them apart.
    const series =
        distinct(x) === rows.length
            ? undefined
            : all.find((i) => i !== x && i !== y && !measures.includes(i) && !isTime(columns[i]) && distinct(i) > 1);
    const line = !(!isNumber(columns[x]) && !isTime(columns[x])) && distinct(x) > 1;
    return { kind: line ? 'line' : 'bar', x, y, series: series ?? null };
}

export function chartData({ columns, rows }: QueryResult, choice: Choice): ChartData {
    const xColumn = columns[choice.x];
    const scale = choice.kind === 'bar' ? 'names' : isTime(xColumn) ? 'time' : isNumber(xColumn) ? 'number' : 'names';
    const place = (value: Cell) =>
        scale === 'time' ? toTime(value) : scale === 'number' ? Number(value ?? Number.NaN) : text(value);

    const used = rows.flatMap((row) => {
        const x = place(row[choice.x]);
        const y = row[choice.y] === null ? Number.NaN : Number(row[choice.y]);
        if (!Number.isFinite(y) || (typeof x === 'number' && !Number.isFinite(x))) return [];
        return [{ x, label: text(row[choice.x]), y, name: choice.series === null ? '' : text(row[choice.series]) }];
    });

    // With too many series the largest are drawn. Colours follow the names'
    // order, so that a series keeps its colour when the numbers change.
    const size = new Map<string, number>();
    for (const r of used) size.set(r.name, (size.get(r.name) ?? 0) + Math.abs(r.y));
    const names = [...size]
        .sort((a, b) => b[1] - a[1])
        .slice(0, MAX_SERIES)
        .map(([name]) => name)
        .sort((a, b) => a.localeCompare(b, 'en', { numeric: true }));
    const series = names.map((name, i) => ({
        key: `s${i}`,
        name: choice.series === null ? columns[choice.y].name : name,
    }));

    const points = new Map<number | string, Point>();
    let added = false;
    for (const r of used) {
        const at = names.indexOf(r.name);
        if (at < 0) continue;
        const key = series[at].key;
        const point = points.get(r.x) ?? { x: r.x, label: r.label };
        if (key in point) added = true;
        point[key] = ((point[key] as number | undefined) ?? 0) + r.y;
        points.set(r.x, point);
    }
    const list = [...points.values()];
    if (scale !== 'names') list.sort((a, b) => (a.x as number) - (b.x as number));
    else if (isTime(xColumn)) list.sort((a, b) => a.label.localeCompare(b.label));
    return {
        points: choice.kind === 'bar' ? list.slice(0, MAX_GROUPS) : list,
        series,
        scale,
        seriesTotal: size.size,
        groupsTotal: list.length,
        added,
        skipped: rows.length - used.length,
    };
}

const DAY_MS = 86_400_000; // 24 h
const TWO_DAYS_MS = 2 * DAY_MS;
const YEAR_MS = 366 * DAY_MS;

/** Labels for the marks of a time axis that spans `from` to `to`. */
export function timeLabels(from: number, to: number): (ms: number) => string {
    const span = to - from;
    const options: Intl.DateTimeFormatOptions =
        span < TWO_DAYS_MS
            ? { hour: '2-digit', minute: '2-digit' }
            : span > YEAR_MS
              ? { month: 'short', year: 'numeric' }
              : { day: 'numeric', month: 'short' };
    const format = new Intl.DateTimeFormat('en-GB', { ...options, timeZone: 'UTC' });
    return (ms) => format.format(ms);
}

/** At most `count` of the points' own positions, evenly spread over the list. */
export function marks(points: Point[], count: number): number[] {
    const step = Math.max(1, Math.ceil(points.length / count));
    return points.filter((_, i) => i % step === 0).map((p) => p.x as number);
}

const COMPACT_FROM = 10_000;
const compact = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });
const full = new Intl.NumberFormat('en-US', { maximumFractionDigits: 6 });
export const axisNumber = (n: number) => (Math.abs(n) >= COMPACT_FROM ? compact.format(n) : full.format(n));
