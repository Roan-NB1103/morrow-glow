// What the page needs to know about the SQL being written: the table that a
// CREATE TABLE names, the tables after FROM and JOIN with their aliases, and
// the place of a warning. It reads words, not grammar: the service decides
// what a query means; here a wrong guess only costs a suggestion.
import type { Table, Warning } from '@/lib/editor';

interface Token {
    /** A name's value, without its quotes and in lower case: names ignore case, as in DuckDB. */
    value: string;
    kind: 'word' | 'quoted' | 'sign';
}

const SKIPPED = String.raw`--[^\n]*|/\*[\s\S]*?(?:\*/|$)|'(?:[^']|'')*(?:'|$)`; // comments and strings
const TOKEN = new RegExp(String.raw`${SKIPPED}|("(?:[^"]|"")*(?:"|$))|([\p{L}_][\p{L}\p{N}_$]*)|[\p{N}]+|\S`, 'gu');

function tokens(sql: string): Token[] {
    const found: Token[] = [];
    for (const match of sql.matchAll(TOKEN)) {
        const [whole, quoted, word] = match;
        if (quoted !== undefined) {
            found.push({
                kind: 'quoted',
                value: quoted.replace(/^"|"$/g, '').replaceAll('""', '"').toLowerCase(),
            });
        } else if (word !== undefined) {
            found.push({ kind: 'word', value: word.toLowerCase() });
        } else if (!/^(?:--|\/\*|')/.test(whole)) {
            found.push({ kind: 'sign', value: whole });
        }
    }
    return found;
}

const isWord = (token: Token | undefined, value: string) => token?.kind === 'word' && token.value === value;
const isSign = (token: Token | undefined, value: string) => token?.kind === 'sign' && token.value === value;
const isName = (token: Token | undefined): token is Token => token !== undefined && token.kind !== 'sign';

/** A name with its schema (a.b.c) from `at` on, and where it ends. */
function readPath(list: Token[], at: number): { path: string[]; next: number } {
    const path: string[] = [];
    let next = at;
    while (isName(list[next])) {
        path.push(list[next].value);
        next += 1;
        if (!isSign(list[next], '.')) break;
        next += 1;
    }
    return { path, next };
}

/** The part before the name; a catalog before it is left aside. */
const schemaIn = (path: string[]) => path.slice(0, -1).at(-1);

/** The table that `CREATE TABLE name AS` names; the schema is null when it is not written. */
export function createdTable(sql: string): { schema: string | null; name: string } | null {
    const list = tokens(sql);
    let at = 0;
    if (!isWord(list[at++], 'create')) return null;
    if (isWord(list[at], 'or') && isWord(list[at + 1], 'replace')) at += 2; // its two words
    if (!isWord(list[at++], 'table')) return null;
    if (isWord(list[at], 'if')) at += 3; // IF NOT EXISTS
    const { path, next } = readPath(list, at);
    const name = path.at(-1);
    if (name === undefined || !isWord(list[next], 'as')) return null;
    return { schema: schemaIn(path) ?? null, name };
}

// Words that can follow a table's name and are not its alias.
const NOT_AN_ALIAS = new Set(
    (
        'anti asof cross except fetch for full group having inner intersect join lateral left limit natural offset on ' +
        'order outer pivot positional qualify returning right sample select semi tablesample union unpivot using ' +
        'where window with'
    ).split(' '),
);

interface Reference {
    path: string[];
    /** The name its columns are written with: the alias, else the table's name. */
    as: string;
}
export interface Scope {
    references: Reference[];
    /** Names defined by WITH; they come before tables. */
    queries: string[];
}

/** The tables after FROM and JOIN, and the queries that WITH names. */
export function scopeOf(sql: string): Scope {
    const list = tokens(sql);
    const scope: Scope = { references: [], queries: [] };
    list.forEach((token, i) => {
        if (isWord(token, 'as') && isSign(list[i + 1], '(') && isName(list[i - 1])) {
            scope.queries.push(list[i - 1].value);
        }
        if (!isWord(token, 'from') && !isWord(token, 'join')) return;
        let at = i + 1;
        do {
            const { path, next } = readPath(list, at);
            const name = path.at(-1);
            if (name === undefined) return;
            at = isWord(list[next], 'as') ? next + 1 : next;
            const alias = list[at];
            const named = isName(alias) && !(alias.kind === 'word' && NOT_AN_ALIAS.has(alias.value));
            if (named) at += 1;
            scope.references.push({ path, as: named ? alias.value : name });
        } while (isSign(list[at++], ','));
    });
    return scope;
}

/** The declared tables that a written name can mean: several when the schema is missing. */
export function matching(tables: Table[], path: string[], queries: string[] = []): Table[] {
    const name = path.at(-1);
    const schema = schemaIn(path);
    if (schema === undefined && name !== undefined && queries.includes(name)) return [];
    return tables.filter(
        (t) => t.name.toLowerCase() === name && (schema === undefined || t.schema.toLowerCase() === schema),
    );
}

/** The schema of the loaded rows, which keep their history; a model that reads it names its key (ADR-0026). */
const BRONZE = 'bronze';
export const isBronze = (schema: string) => schema.toLowerCase() === BRONZE;
/** Whether a written full name is a Bronze table's. */
export const namesBronze = (name: string) => isBronze(name.split('.')[0].replaceAll('"', ''));

// DuckDB's reserved words (duckdb_keywords(), DuckDB 2.0.1): as a name they need quotes.
const RESERVED = new Set(
    (
        'all analyse analyze and any array as asc asymmetric both case cast check collate column constraint create ' +
        'default deferrable desc describe distinct do else end except false fetch for foreign from group having in ' +
        'initially intersect into lambda lateral leading limit not null offset on only or order pivot pivot_longer ' +
        'pivot_wider placing primary qualify references returning select show some summarize symmetric table then to ' +
        'trailing true union unique unpivot using variadic when where window with'
    ).split(' '),
);

/** A name as it is written in SQL: in quotes when it needs them. */
export function written(name: string): string {
    const plain = /^[a-z_][a-z0-9_]*$/i.test(name) && !RESERVED.has(name.toLowerCase());
    return plain ? name : `"${name.replaceAll('"', '""')}"`;
}

/** A table's or a model's full name, for people and as a key. */
export const fullName = (table: { schema: string; name: string }) => `${table.schema}.${table.name}`;
/** The same as SQL. */
export const writtenTable = (table: { schema: string; name: string }) =>
    `${written(table.schema)}.${written(table.name)}`;

/**
 * Where a warning's name stands in `sql`, as string offsets; null when the
 * text there is another one. The service counts characters (code points),
 * a string counts UTF-16 units: an emoji before the name counts twice.
 */
export function placeOf(sql: string, warning: Pick<Warning, 'line' | 'column' | 'name'>) {
    const lines = sql.split('\n');
    const line = lines[warning.line - 1];
    if (line === undefined || warning.name === '') return null;
    const before = Array.from(line).slice(0, warning.column - 1);
    const from =
        lines.slice(0, warning.line - 1).reduce((sum, text) => sum + text.length + 1, 0) + before.join('').length;
    const to = from + warning.name.length;
    return sql.slice(from, to) === warning.name ? { from, to } : null;
}

/** Whether the name between `before` and `after` stands alone, without a schema or more letters. */
export const standsAlone = (before: string, after: string) =>
    !/[\p{L}\p{N}_$."]/u.test(before) && !/^[\p{L}\p{N}_$"]/u.test(after);

/** The schema of the tables made for reports. */
const GOLD = 'gold';
const ofType = (table: Table, type: RegExp) => table.columns?.find((c) => type.test(c.type));
/** The column that places a row on a day: a date before a time. */
const DATE = /^DATE$/i;
const dayOf = (table: Table) => ofType(table, DATE) ?? ofType(table, /^TIMESTAMP/i);

/**
 * The table that examples use: a built one, so that the example runs. First
 * choice is a Gold table with a date and an amount: things that happened, such
 * as sales, which say more to a newcomer than a list of days or of versions.
 * Then a Gold table with any day or time, then any table with one, then any.
 * Never a Bronze one: its rows would be counted once for each version.
 */
export function exampleTable(tables: Table[]): Table | undefined {
    const built = tables.filter((t) => t.columns !== null && !isBronze(t.schema));
    const gold = built.filter((t) => t.schema.toLowerCase() === GOLD && dayOf(t) !== undefined);
    return gold.find((t) => ofType(t, DATE) && ofType(t, /^DECIMAL/i)) ?? gold[0] ?? built.find(dayOf) ?? built[0];
}

/** A new query's text: it runs as it is, and counts rows per day where it can, so that there is something to chart. */
export function starter(tables: Table[]): string {
    const table = exampleTable(tables);
    if (table === undefined) {
        return '-- Write one SELECT. Name each table with its schema: schema.table\nselect 1 as one\n';
    }
    const dated = dayOf(table);
    if (dated === undefined) return firstRows(table);
    const column = written(dated.name);
    const [day, by] = DATE.test(dated.type) ? [column, column] : [`cast(${column} as date) as day`, '1'];
    return `-- Rows per day: run it, then open the Chart tab.
select
    ${day},
    count(*) as row_count
from ${writtenTable(table)}
group by ${by}
order by ${by}
`;
}

/** Rows that show what a table holds; a project choice, far below a preview's limit. */
const FIRST_ROWS_COUNT = 100;
/** The first rows of a table. */
export const firstRows = (table: { schema: string; name: string }) =>
    `select *\nfrom ${writtenTable(table)}\nlimit ${FIRST_ROWS_COUNT}\n`;

/** Rows that only one of two tables has, over the columns that both have; null when they share none. */
export function differences(mine: Table, theirs: Table): string | null {
    const other = new Set(theirs.columns?.map((c) => c.name));
    const shared = (mine.columns ?? []).filter((c) => other.has(c.name)).map((c) => written(c.name));
    if (shared.length === 0) return null;
    const columns = shared.join(', ');
    const only = (one: Table, not: Table) =>
        `select '${fullName(one)}' as only_in, * from (
    select ${columns} from ${writtenTable(one)}
    except all
    select ${columns} from ${writtenTable(not)}
)`;
    return `-- Rows that only one of the two tables has. No row: the tables are equal.
${only(mine, theirs)}
union all
${only(theirs, mine)}
order by ${shared[0]}, only_in
`;
}
