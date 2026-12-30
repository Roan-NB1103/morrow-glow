// What the model editor offers while a name is typed, from the list of declared
// tables. A table is offered with its full name also when only its own name is
// typed; the same name in several schemas gives one entry for each, in the
// list's order.
import type { Table } from '@/lib/editor';
import { fullName, matching, scopeOf, written, writtenTable } from '@/lib/sqlText';

interface Option {
    label: string;
    displayLabel?: string;
    detail?: string;
    type: string;
    apply?: string;
}
/** The part of CodeMirror's CompletionContext used here. */
interface Context {
    pos: number;
    explicit: boolean;
    state: { doc: { toString(): string } };
    matchBefore(pattern: RegExp): { from: number; text: string } | null;
    tokenBefore(types: readonly string[]): unknown;
}

const PATH = /(?:(?:[\p{L}_][\p{L}\p{N}_$]*|"[^"]*")\s*\.\s*)*(?:[\p{L}_][\p{L}\p{N}_$]*)?$/u;
const WORD = /^[\p{L}\p{N}_$]*$/u;

const kinds: Record<Table['kind'], string> = { model: 'model', source: 'loaded rows', saved: 'your model' };
const detailOf = (table: Table) => (table.columns === null ? `${kinds[table.kind]}, not built` : kinds[table.kind]);
const columnsOf = (table: Table, detail: (type: string) => string): Option[] =>
    (table.columns ?? []).map((c) => ({
        label: c.name,
        detail: detail(c.type.toLowerCase()),
        type: 'property',
        apply: written(c.name),
    }));

function options(tables: Table[], sql: string, path: string[], tableExpected: boolean): Option[] {
    const [first, ...more] = path;
    if (more.length > 0) return matching(tables, path).flatMap((t) => columnsOf(t, (type) => type));
    const { references, queries } = scopeOf(sql);
    if (first !== undefined) {
        const inSchema = tables
            .filter((t) => t.schema.toLowerCase() === first)
            .map((t) => ({ label: t.name, detail: detailOf(t), type: 'type', apply: written(t.name) }));
        const meant = [
            ...new Set(references.filter((r) => r.as === first).flatMap((r) => matching(tables, r.path, queries))),
        ];
        // Without its schema the name can mean several tables: the detail says whose column it is.
        const several = meant.length > 1;
        return [
            ...inSchema,
            ...meant.flatMap((t) => columnsOf(t, (type) => (several ? `${type}, ${fullName(t)}` : type))),
        ];
    }
    const named = [
        ...tables.map((t) => ({
            label: t.name,
            displayLabel: fullName(t),
            detail: detailOf(t),
            type: 'type',
            apply: writtenTable(t),
        })),
        ...[...new Set(tables.map((t) => t.schema))].map((label) => ({ label, detail: 'schema', type: 'namespace' })),
        ...[...new Set(queries)].map((label) => ({ label, detail: 'with', type: 'constant', apply: written(label) })),
    ];
    if (tableExpected) return named;
    const read = [...new Set(references.flatMap((r) => matching(tables, r.path, queries)))];
    const aliases = [...new Set(references.filter((r) => r.as !== r.path.at(-1)).map((r) => r.as))];
    return [
        ...read.flatMap((t) => columnsOf(t, () => fullName(t))),
        ...aliases.map((label) => ({ label, detail: 'alias', type: 'constant', apply: written(label) })),
        ...named,
    ];
}

export function complete(context: Context, tables: Table[]) {
    if (context.tokenBefore(['LineComment', 'BlockComment', 'String', 'QuotedIdentifier']) !== null) return null;
    const match = context.matchBefore(PATH);
    if (match === null || (match.text === '' && !context.explicit)) return null;
    const parts = match.text.split('.').map((part) => part.trim().replace(/^"|"$/g, '').toLowerCase());
    const typed = /[\p{L}\p{N}_$]*$/u.exec(match.text)?.[0].length ?? 0;
    const sql = context.state.doc.toString();
    const tableExpected = /\b(?:from|join)\s+$/i.test(sql.slice(0, match.from));
    const found = options(tables, sql, parts.slice(0, -1), tableExpected);
    if (found.length === 0) return null;
    return {
        from: context.pos - typed,
        options: found,
        validFor: WORD,
        // The typed letters are matched with the table's own name, which stands after the schema.
        getMatch: (option: Option, matched?: readonly number[]) => {
            const shift = (option.displayLabel?.length ?? option.label.length) - option.label.length;
            return (matched ?? []).map((n) => n + shift);
        },
    };
}
