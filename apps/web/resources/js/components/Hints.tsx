import { useRef } from 'react';

import { Button } from '@/components/ui/button';
import type { Table, Warning } from '@/lib/editor';
import { matching, writtenTable } from '@/lib/sqlText';

/** A name that several tables have; its replacement is the table that was read. */
const AMBIGUOUS = 'schema_ambiguous';

export interface Hint extends Warning {
    id: number;
    /** Whether its name is marked in the editor, so that the full name can be written there. */
    placed: boolean;
}

// The warnings of the last run or save, beside its result. Each has a button
// that writes the full name into the SQL; a name that several tables have
// gets one button for each of them, because only the person knows which is meant.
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
    const heading = useRef<HTMLParagraphElement>(null);
    const placed = hints.filter((h) => h.placed);
    const choices = (hint: Hint) => {
        if (hint.code !== AMBIGUOUS) return [hint.replacement];
        const path = hint.name.replaceAll('"', '').toLowerCase().split('.');
        return [...new Set([...matching(tables, path).map(writtenTable), hint.replacement])];
    };
    const write = (texts: Map<number, string>) => {
        onWrite(texts);
        // The button goes away: the focus stays here while there is more to do.
        if (hints.some((h) => !texts.has(h.id))) heading.current?.focus();
    };
    return (
        <section
            aria-label="Warnings"
            className="grid gap-3 rounded-lg border border-warning/50 bg-warning/8 px-4 py-3 text-sm"
        >
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                <p ref={heading} tabIndex={-1} role="status" className="font-medium outline-none">
                    {hints.length === 1 ? '1 warning' : `${hints.length} warnings`}: write tables with their schema
                </p>
                {placed.length > 1 && (
                    <Button
                        size="sm"
                        variant="outline"
                        onClick={() => write(new Map(placed.map((h) => [h.id, h.replacement])))}
                    >
                        Write all {placed.length}
                        {placed.some((h) => h.code === AMBIGUOUS) && ' as they were read'}
                    </Button>
                )}
            </div>
            <ul className="grid gap-3">
                {hints.map((hint) => (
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
                            <span className="flex flex-wrap gap-2">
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
        </section>
    );
}
