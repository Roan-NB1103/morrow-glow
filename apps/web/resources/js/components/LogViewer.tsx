import { useEffect, useMemo, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { parseLine, plain, PLAIN, type Style } from '@/lib/ansi';
import { cn } from '@/lib/utils';

// One line of a log. `level` and `step` are set for events, not for raw output.
export interface LogLine {
    key: string;
    time?: string | null;
    level?: string | null;
    step?: string | null;
    text: string;
}

// Lines kept on the page; a longer log is trimmed from the start (the download has it all).
export const MAX_LINES = 20000;

const LEVEL: Record<string, string> = {
    critical: 'text-red-300',
    error: 'text-red-400',
    warning: 'text-yellow-300',
    info: 'text-sky-300',
    debug: 'text-neutral-500',
};

function clock(value: string | null | undefined): string {
    if (!value) return '';
    return new Date(value).toISOString().slice(11, 23); // HH:MM:SS.mmm of the ISO time
}

/**
 * A terminal-style log panel for reading: dark, monospace, colour sequences
 * drawn, the newest line followed while `live` (until the reader scrolls up).
 * Text is shown as text only; nothing in a line is run or linked.
 */
export default function LogViewer({
    label,
    lines,
    live,
    trimmed = false,
    levels = false,
    download,
    empty,
}: {
    label: string;
    lines: LogLine[];
    live: boolean;
    trimmed?: boolean;
    levels?: boolean;
    download: { name: string; text: () => string };
    empty: string;
}) {
    const [query, setQuery] = useState('');
    const [minimum, setMinimum] = useState<'all' | 'info' | 'warning'>('all');
    const [follow, setFollow] = useState(true);
    const panel = useRef<HTMLDivElement>(null);

    const shown = useMemo(() => {
        const q = query.trim().toLowerCase();
        const keep = (line: LogLine) => {
            if (levels && minimum !== 'all') {
                const allowed =
                    minimum === 'info' ? ['critical', 'error', 'warning', 'info'] : ['critical', 'error', 'warning'];
                if (!allowed.includes(line.level ?? '')) return false;
            }
            if (q === '') return true;
            return `${line.step ?? ''} ${plain(line.text)}`.toLowerCase().includes(q);
        };
        // A colour that a line opens continues on the lines after it.
        let style: Style = PLAIN;
        return lines
            .map((line) => {
                const parsed = parseLine(line.text, style);
                style = parsed.style;
                return { line, segments: parsed.segments };
            })
            .filter(({ line }) => keep(line));
    }, [lines, query, minimum, levels]);

    useEffect(() => {
        const el = panel.current;
        if (el && follow) el.scrollTop = el.scrollHeight;
    }, [shown, follow]);

    const onScroll = () => {
        const el = panel.current;
        if (!el) return;
        const atEnd = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
        if (atEnd !== follow) setFollow(atEnd);
    };

    const save = () => {
        const blob = new Blob([download.text()], { type: 'text/plain;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = download.name;
        a.click();
        URL.revokeObjectURL(url);
    };

    return (
        <div className="grid gap-2">
            <div className="flex flex-wrap items-center gap-2">
                <input
                    type="search"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Search"
                    aria-label={`Search ${label}`}
                    className="h-8 w-48 rounded-md border bg-background px-2 text-sm"
                />
                {levels && (
                    <select
                        value={minimum}
                        onChange={(e) => setMinimum(e.target.value as typeof minimum)}
                        aria-label="Lowest level shown"
                        className="h-8 rounded-md border bg-background px-2 text-sm"
                    >
                        <option value="all">All levels</option>
                        <option value="info">Info and above</option>
                        <option value="warning">Warnings and errors</option>
                    </select>
                )}
                <label className="flex items-center gap-1.5 text-sm">
                    <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
                    Follow newest
                </label>
                <Button size="sm" variant="outline" onClick={save} disabled={lines.length === 0}>
                    Download
                </Button>
                <span className="ml-auto text-xs text-muted-foreground" aria-live="polite">
                    {live && (
                        <span className="mr-2 inline-flex items-center gap-1 text-sky-700 dark:text-sky-300">
                            <span aria-hidden className="size-1.5 animate-pulse rounded-full bg-current" />
                            Live
                        </span>
                    )}
                    {shown.length === lines.length
                        ? `${lines.length} lines`
                        : `${shown.length} of ${lines.length} lines`}
                </span>
            </div>
            <div
                ref={panel}
                onScroll={onScroll}
                role="log"
                aria-label={label}
                tabIndex={0}
                className="h-[28rem] overflow-auto rounded-md bg-neutral-950 p-3 font-mono text-xs leading-5 text-neutral-200 focus:outline-2 focus:outline-sky-500"
            >
                {trimmed && (
                    <div className="text-neutral-500">
                        … earlier lines are not kept: the page keeps the newest {MAX_LINES} lines.
                    </div>
                )}
                {lines.length === 0 ? (
                    <div className="text-neutral-500">{empty}</div>
                ) : (
                    shown.map(({ line, segments }) => (
                        <div key={line.key} className="flex gap-3 whitespace-pre-wrap break-all">
                            {line.time !== undefined && (
                                <span className="shrink-0 select-none text-neutral-500">{clock(line.time)}</span>
                            )}
                            {levels && (
                                <span className={cn('w-14 shrink-0 select-none uppercase', LEVEL[line.level ?? ''])}>
                                    {line.level ?? ''}
                                </span>
                            )}
                            {line.step && <span className="shrink-0 text-neutral-400">{line.step}</span>}
                            <span className="min-w-0">
                                {segments.map((s, i) => (
                                    <span key={i} className={s.className || undefined}>
                                        {s.text}
                                    </span>
                                ))}
                            </span>
                        </div>
                    ))
                )}
            </div>
        </div>
    );
}
