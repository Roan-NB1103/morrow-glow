// The model editor's calls to this app's JSON routes (/editor/...), which pass
// the Control Plane's answers on (docs/architecture/interfaces.md, IF-WEB).
import type { Run } from '@/lib/runs';

/** A schema and a name together identify a model or a table: the name alone does not. */
export interface ModelId {
    schema: string;
    name: string;
}
export interface Model extends ModelId {
    custom: boolean;
    sql: string;
    /** Full names of the tables it reads. */
    depends_on: string[];
    /** Why the pipeline leaves a saved model out. */
    problem: string | null;
    /** The columns that identify one row, as they were saved. */
    key: string[] | null;
    check: RowCheck | null;
}
/** Something about the rows of a Silver table that may not be meant (ADR-0026). */
export interface RowWarning {
    code: string;
    message: string;
    count: number | null;
}
/** The rows of the last save beside those of the Bronze table that it reads. */
export interface RowCheck {
    rows: number;
    bronze_rows: number;
    /** The column that tells the source's rows apart, and how many values it has. */
    row_column: string | null;
    row_column_distinct: number | null;
    not_compared: string[];
    warnings: RowWarning[];
}
/** SQL that makes a Silver table from a Bronze table, as a start. */
export interface Draft {
    name: string;
    /** The project's Silver table of the same Bronze table. */
    project_table: string | null;
    key: string[];
    bronze_rows: number;
    rows: number;
    sql: string;
    warnings: RowWarning[];
}
export interface Table extends ModelId {
    kind: 'model' | 'source' | 'saved';
    /** null while the table is not built. */
    columns: Column[] | null;
}
export interface Column {
    name: string;
    type: string;
}
/** The code of the caution that a query reads a Bronze table: its numbers can be too high. */
export const READS_BRONZE = 'reads_bronze';
/** A hint about the SQL that was sent; it never stops a run or a save. */
export interface Warning {
    code: string;
    message: string;
    /** From 1; the column counts characters. */
    line: number;
    column: number;
    /** The text found there. */
    name: string;
    /** The full name to write instead; for a Bronze table its Silver table, null when it has none. */
    replacement: string | null;
}
/** How a query would be saved as a model: the service works it out, nobody chooses it. */
export interface SavePlan {
    schema: string;
    /** Full names of the tables it reads. */
    depends_on: string[];
    /** Why it cannot be saved. */
    problem: string | null;
    /** It reads a Bronze table: a save names the columns that identify one row. */
    key_required: boolean;
    /** The columns to choose from, the proposed one first. */
    key_columns: string[];
}
export type Cell = string | number | boolean | null;
export interface QueryResult {
    columns: Column[];
    rows: Cell[][];
    truncated: boolean;
    compiled_sql: string;
    elapsed_ms: number;
    warnings: Warning[];
}
export interface QueryAnswer extends QueryResult {
    model: SavePlan;
}

let handedOver: string | null = null;
/** SQL from another page (a metric's chart), for the editor that opens next. */
export const handOver = (sql: string | null) => {
    handedOver = sql;
};
export const handedSql = () => handedOver;

/** A refused or failed call; `status` is 0 without an answer from this app. */
export class ApiError extends Error {
    constructor(
        message: string,
        readonly status: number,
        readonly code: string | null,
    ) {
        super(message);
    }
}

// Sent for browsers that do not mark a request as same-origin (the framework's
// PreventRequestForgery then compares this token with the session's).
function xsrfToken(): string {
    const pair = document.cookie.split('; ').find((c) => c.startsWith('XSRF-TOKEN='));
    return pair === undefined ? '' : decodeURIComponent(pair.slice(pair.indexOf('=') + 1));
}

export async function call<T>(method: string, path: string, body?: object, signal?: AbortSignal): Promise<T> {
    let response: Response;
    try {
        response = await fetch(path, {
            method,
            credentials: 'same-origin',
            redirect: 'manual',
            signal,
            headers: { Accept: 'application/json', 'Content-Type': 'application/json', 'X-XSRF-TOKEN': xsrfToken() },
            body: body === undefined ? undefined : JSON.stringify(body),
        });
    } catch (e) {
        if (signal?.aborted) throw e;
        throw new ApiError('The web UI does not answer. Your text is still here; try again.', 0, null);
    }
    // Without a session every route answers with a redirect to the sign-in page.
    if (response.type === 'opaqueredirect') {
        throw new ApiError('You are signed out. Sign in in another tab, then try again here.', 0, 'signed_out');
    }
    const answer = (await response.json().catch(() => null)) as Record<string, unknown> | null;
    if (!response.ok) {
        const text = [answer?.error, answer?.message].find((t) => typeof t === 'string' && t !== '');
        throw new ApiError(
            (text as string | undefined) ?? `The server answered ${response.status}.`,
            response.status,
            typeof answer?.code === 'string' ? answer.code : null,
        );
    }
    return answer as T;
}

export const runQuery = (sql: string) => call<QueryAnswer>('POST', '/editor/query', { sql });
const modelPath = ({ schema, name }: ModelId) =>
    `/editor/models/${encodeURIComponent(schema)}/${encodeURIComponent(name)}`;
export const saveModel = (model: ModelId, sql: string, key: string[] | null) =>
    call<QueryResult & ModelId & Pick<Model, 'depends_on' | 'key' | 'check'>>('PUT', modelPath(model), { sql, key });
/** `table` is the full name of a Bronze table. */
export const draftModel = (table: string) => call<Draft>('POST', '/editor/draft', { table });
export const deleteModel = (model: ModelId) => call<ModelId>('DELETE', modelPath(model));
/** One model by its full name (gold.orders), an own pipeline, or neither: the whole project pipeline. */
export interface RunTarget {
    model?: string;
    pipeline?: string;
}
export const startRun = (idempotency_key: string, target: RunTarget) =>
    call<Run>('POST', '/editor/runs', { idempotency_key, ...target });
export const readRun = (id: string, signal: AbortSignal) => call<Run>('GET', `/editor/runs/${id}`, undefined, signal);

/** What an own pipeline builds (ADR-0026); `tables` are full names. */
export interface PipelineTables {
    tables: string[];
    include_upstream: boolean;
    load_new_data: boolean;
}
export const savePipeline = (name: string, tables: PipelineTables) =>
    call<{ name: string }>('PUT', `/pipelines/${encodeURIComponent(name)}`, tables);
export const deletePipeline = (name: string) =>
    call<{ name: string }>('DELETE', `/pipelines/${encodeURIComponent(name)}`);

/**
 * An error's text with the line of the editor it is about.
 *
 * DuckDB names a line ("LINE 3: from t") of the text it ran. The editor
 * service runs a query inside another one, one line further down, so every
 * error but a parser error counts one line too many. The quoted text decides
 * which line is meant; without a match the message stays as it is.
 */
export function locate(message: string, sql: string): { text: string; line: number | null } {
    const own = /^Line (\d+):/.exec(message);
    if (own !== null) return { text: message, line: Number(own[1]) };
    const quoted = /^LINE (\d+): (.*)$/m.exec(message);
    if (quoted === null) return { text: message, line: null };
    const [whole, digits, excerpt] = quoted;
    const said = Number(digits);
    const words = excerpt.replace(/^\.\.\.|\.\.\.$/g, '').trim();
    const lines = sql.split('\n');
    const candidates = message.startsWith('Parser Error') ? [said] : [said - 1, said];
    const line = candidates.find((n) => words !== '' && lines[n - 1]?.includes(words));
    if (line === undefined || line === said) return { text: message, line: line ?? null };
    const [before, after] = [message.slice(0, quoted.index), message.slice(quoted.index + whole.length)];
    // The marker below moves along when the number gets shorter (10 to 9).
    const shift = digits.length - String(line).length;
    const marker = shift > 0 ? after.replace(new RegExp(`^\\n {${shift}}`), '\n') : after;
    return { text: `${before}LINE ${line}: ${excerpt}${marker}`, line };
}

const SECOND_MS = 1000;
export function elapsed(ms: number): string {
    return ms < SECOND_MS ? `${ms} ms` : `${(ms / SECOND_MS).toFixed(1)} s`;
}
