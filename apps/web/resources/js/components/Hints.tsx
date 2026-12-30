import { useRef } from 'react';

import { Button } from '@/components/ui/button';
import { READS_BRONZE, type Table, type Warning } from '@/lib/editor';
import { matching, writtenTable } from '@/lib/sqlText';

/** A name that several tables have; its replacement is the table that was read. */
const AMBIGUOUS = 'schema_ambiguous';

export interface Hint extends Warning {
    id: number;
    /** Whether its name is marked in the editor, so that the full name can be written there. */
    placed: boolean;
}

// The warnings of the last run or save, beside its result. Each has buttons
// that write a full name into the SQL; a name that several tables have gets
// one button for each of them, because only the person knows which is meant.
// The cautions about Bronze tables stand apart: their button changes the
// result, so "Write all" leaves them out.
export default function Hints({
    hints,
    tables,
    onWrite,
    onShow,
}: {
    hints: Hint[];
    tables: Table[];
    onWrite: (texts: Map<number, string>) => void;
    onShow: (id: number) => void;
}) {
    const section = useRef<HTMLElement>(null);
    const cautions = hints.filter((h) => h.code === READS_BRONZE);
    const names = hints.filter((h) => h.code !== READS_BRONZE);
    const all = new Map(names.flatMap((h) => (h.placed && h.replacement !== null ? [[h.id, h.replacement]] : [])));
    const choices = (hint: Hint) => {
        const written = hint.replacement === null ? [] : [hint.replacement];
        if (hint.code !== AMBIGUOUS) return written;
        const path = hint.name.replaceAll('"', '').toLowerCase().split('.');
        return [...new Set([...matching(tables, path).map(writtenTable), ...written])];
    };
    const write = (texts: Map<number, string>) => {
        onWrite(texts);
        // The button goes away: the focus stays here while there is more to do.
        if (hints.some((h) => !texts.has(h.id))) section.current?.focus();
    };
    const list = (shown: Hint[]) => (
        <ul className="grid grid-cols-1 gap-3">
            {shown.map((hint) => (
                <li key={hint.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                    <p className="min-w-0 flex-1 basis-64 break-words text-muted-foreground">
                        {hint.placed ? (
                            <button
                                type="button"
                                onClick={() => onShow(hint.id)}
                                className="text-foreground underline underline-offset-2"
                            >
                                Line {hint.line}
                            </button>
                        ) : (
                            <span className="text-foreground">Line {hint.line}</span>
                        )}
                        : {hint.message}
                    </p>
                    {hint.placed && (
                        <span className="flex max-w-full flex-wrap gap-2">
                            {choices(hint).map((name) => (
                                <Button
                                    key={name}
                                    size="sm"
                                    variant="outline"
                                    onClick={() => write(new Map([[hint.id, name]]))}
                                    className="max-w-full"
                                >
                                    <span className="truncate">
                                        Write <span className="font-mono text-xs">{name}</span>
                                    </span>
                                </Button>
                            ))}
                        </span>
                    )}
                </li>
            ))}
        </ul>
    );
    return (
        <section
            ref={section}
            tabIndex={-1}
            aria-label="Warnings"
            className="grid grid-cols-1 gap-4 rounded-lg border border-warning/50 bg-warning/8 px-4 py-3 text-sm outline-none"
        >
            {cautions.length > 0 && (
                <div className="grid grid-cols-1 gap-3">
                    <p role="status" className="font-medium">
                        Caution: check the numbers
                    </p>
                    {list(cautions)}
                </div>
            )}
            {names.length > 0 && (
                <div className="grid grid-cols-1 gap-3">
                    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                        <p role="status" className="font-medium">
                            {names.length === 1 ? '1 warning' : `${names.length} warnings`}: write tables with their
                            schema
                        </p>
                        {all.size > 1 && (
                            <Button size="sm" variant="outline" onClick={() => write(all)}>
                                Write all {all.size}
                                {names.some((h) => h.placed && h.code === AMBIGUOUS) && ' as they were read'}
                            </Button>
                        )}
                    </div>
                    {list(names)}
                </div>
            )}
        </section>
    );
}
