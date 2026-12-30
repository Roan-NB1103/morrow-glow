import { router, usePage } from '@inertiajs/react';
import { useEffect, useMemo, useRef, useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import ScrollEdges from '@/components/ScrollEdges';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import AppLayout from '@/layouts/AppLayout';
import { type CatalogProps, type CatalogTable, reachable } from '@/lib/catalog';

// A layered left-to-right graph, as dbt docs and most lineage tools draw it:
// a table's column is its depth (the longest upstream path), so every edge
// runs to the right. Tables are buttons over an SVG of the edges; choosing
// one highlights everything upstream and downstream of it.
const W = 176;
const H = 34;
const COL = W + 64;
const ROW = H + 10;
const PAD = 8;

interface Placed {
    table: CatalogTable;
    x: number;
    y: number;
}

function layout(tables: CatalogTable[]): { placed: Map<string, Placed>; width: number; height: number } {
    const byKey = new Map(tables.map((t) => [t.key, t]));
    const depth = new Map<string, number>();
    const depthOf = (key: string, path: Set<string>): number => {
        const known = depth.get(key);
        if (known !== undefined) return known;
        if (path.has(key)) return 0; // a cycle cannot come from dbt; guard anyway
        path.add(key);
        const ups = (byKey.get(key)?.upstream ?? []).filter((k) => byKey.has(k));
        const d = ups.length === 0 ? 0 : 1 + Math.max(...ups.map((k) => depthOf(k, path)));
        path.delete(key);
        depth.set(key, d);
        return d;
    };
    const columns: CatalogTable[][] = [];
    for (const t of tables) (columns[depthOf(t.key, new Set())] ??= []).push(t);
    // Order each column by the mean row of its upstream tables (the barycenter
    // heuristic of layered graph drawing), so that edges cross less.
    const placed = new Map<string, Placed>();
    let rows = 0;
    columns.forEach((column, c) => {
        const rowOf = (t: CatalogTable) => {
            const ys = t.upstream.flatMap((k) => (placed.has(k) ? [(placed.get(k) as Placed).y] : []));
            return ys.length === 0 ? Infinity : ys.reduce((a, b) => a + b, 0) / ys.length;
        };
        const ordered =
            c === 0 ? column : [...column].sort((a, b) => rowOf(a) - rowOf(b) || a.name.localeCompare(b.name));
        ordered.forEach((table, r) => placed.set(table.key, { table, x: PAD + c * COL, y: PAD + r * ROW }));
        rows = Math.max(rows, column.length);
    });
    const height = PAD * 2 + rows * ROW - 10; // PAD above and below, less the last row's 10 px gap
    return { placed, width: PAD * 2 + Math.max(columns.length - 1, 0) * COL + W, height }; // PAD left and right
}

function initialSelection(url: string): string | null {
    const query = url.split('?')[1] ?? '';
    return new URLSearchParams(query).get('table');
}

export default function LineagePage({ catalog, error, source }: CatalogProps) {
    const { url } = usePage();
    const tables = useMemo(() => catalog?.tables ?? [], [catalog]);
    const byKey = useMemo(() => new Map(tables.map((t) => [t.key, t])), [tables]);
    const { placed, width, height } = useMemo(() => layout(tables), [tables]);
    const [selected, setSelected] = useState<string | null>(() => initialSelection(url));
    const chosen = selected !== null ? byKey.get(selected) : undefined;
    const ups = useMemo(() => (chosen ? reachable(byKey, chosen.key, 'upstream') : new Set<string>()), [byKey, chosen]);
    const downs = useMemo(
        () => (chosen ? reachable(byKey, chosen.key, 'downstream') : new Set<string>()),
        [byKey, chosen],
    );
    const inPath = (key: string) => !chosen || key === chosen.key || ups.has(key) || downs.has(key);
    const select = (key: string | null) => {
        setSelected(key);
        window.history.replaceState(
            window.history.state,
            '',
            key ? `/lineage?table=${encodeURIComponent(key)}` : '/lineage',
        );
    };
    const nameOf = (key: string) => byKey.get(key)?.name ?? key;
    // Bring the chosen table into view, e.g. on a phone where the graph scrolls sideways.
    const chosenRef = useRef<HTMLButtonElement | null>(null);
    useEffect(() => {
        chosenRef.current?.scrollIntoView({ block: 'nearest', inline: 'center' });
    }, [selected]);

    return (
        <AppLayout
            title="Lineage"
            actions={
                <Button variant="outline" onClick={() => router.reload()}>
                    Refresh
                </Button>
            }
        >
            <p className="text-xs text-muted-foreground">Source: {source}</p>
            {error !== null && <ControlPlaneError error={error} />}
            {catalog !== null && (
                <>
                    <Card>
                        <CardHeader>
                            <CardTitle>Table lineage</CardTitle>
                            <CardDescription>
                                {tables.length} tables, {catalog.edges.length} dependencies, from the newest dbt run.
                                Choose a table to follow it upstream and downstream.
                            </CardDescription>
                        </CardHeader>
                        <CardContent>
                            <ScrollEdges>
                                <div className="relative" style={{ width, height }}>
                                    <svg width={width} height={height} className="absolute inset-0" aria-hidden="true">
                                        {catalog.edges.map((edge) => {
                                            const a = placed.get(edge.from);
                                            const b = placed.get(edge.to);
                                            if (!a || !b) return null;
                                            const x1 = a.x + W;
                                            const y1 = a.y + H / 2;
                                            const x2 = b.x;
                                            const y2 = b.y + H / 2;
                                            const mid = (x1 + x2) / 2;
                                            const lit = chosen !== undefined && inPath(edge.from) && inPath(edge.to);
                                            return (
                                                <path
                                                    key={`${edge.from}>${edge.to}`}
                                                    d={`M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`}
                                                    fill="none"
                                                    strokeWidth={lit ? 2 : 1} // px: thicker when lit
                                                    className={
                                                        lit
                                                            ? 'stroke-foreground'
                                                            : chosen
                                                              ? 'stroke-border'
                                                              : 'stroke-muted-foreground/50'
                                                    }
                                                />
                                            );
                                        })}
                                    </svg>
                                    {[...placed.values()].map(({ table, x, y }) => (
                                        <button
                                            key={table.key}
                                            ref={table.key === selected ? chosenRef : undefined}
                                            type="button"
                                            onClick={() => select(table.key === selected ? null : table.key)}
                                            aria-pressed={table.key === selected}
                                            title={`${table.name} (${table.layer ?? 'no layer'})`}
                                            style={{ left: x, top: y, width: W, height: H }}
                                            className={[
                                                'absolute flex items-center justify-between gap-2 rounded-md border bg-card px-2 text-left text-xs transition-opacity',
                                                table.key === selected
                                                    ? 'border-foreground ring-2 ring-foreground/20'
                                                    : 'border-border',
                                                inPath(table.key) ? 'opacity-100' : 'opacity-35',
                                            ].join(' ')}
                                        >
                                            <span className="truncate font-medium">{table.name}</span>
                                            <span className="shrink-0 text-muted-foreground capitalize">
                                                {table.layer ?? ''}
                                            </span>
                                        </button>
                                    ))}
                                </div>
                            </ScrollEdges>
                        </CardContent>
                    </Card>
                    {chosen && (
                        <Card aria-live="polite">
                            <CardHeader>
                                <CardTitle>
                                    {chosen.name} <Badge variant="secondary">{chosen.kind ?? '—'}</Badge>
                                </CardTitle>
                                <CardDescription>
                                    <span className="capitalize">{chosen.layer ?? 'No layer'}</span>
                                    {chosen.materialized && ` · ${chosen.materialized}`}
                                    {chosen.path && ` · ${chosen.path}`}
                                </CardDescription>
                            </CardHeader>
                            <CardContent className="grid gap-4 sm:grid-cols-2">
                                {(['upstream', 'downstream'] as const).map((field) => (
                                    <section key={field} aria-label={field}>
                                        <h3 className="mb-1 text-sm font-medium">
                                            {field === 'upstream' ? 'Upstream' : 'Downstream'} ({chosen[field].length}{' '}
                                            direct, {(field === 'upstream' ? ups : downs).size} in all)
                                        </h3>
                                        {chosen[field].length === 0 ? (
                                            <p className="text-sm text-muted-foreground">None.</p>
                                        ) : (
                                            <ul className="flex flex-wrap gap-1">
                                                {chosen[field].map((key) => (
                                                    <li key={key}>
                                                        <Button size="sm" variant="outline" onClick={() => select(key)}>
                                                            {nameOf(key)}
                                                        </Button>
                                                    </li>
                                                ))}
                                            </ul>
                                        )}
                                    </section>
                                ))}
                            </CardContent>
                        </Card>
                    )}
                </>
            )}
        </AppLayout>
    );
}
