import { Link, router } from '@inertiajs/react';
import { useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import AppLayout from '@/layouts/AppLayout';
import type { CatalogProps } from '@/lib/catalog';

export default function CatalogPage({ catalog, error, source }: CatalogProps) {
    const [layer, setLayer] = useState<string>('all');
    const [query, setQuery] = useState('');
    const tables = catalog?.tables ?? [];
    const layers = ['all', ...new Set(tables.map((t) => t.layer ?? 'other'))];
    const needle = query.trim().toLowerCase();
    const shown = tables.filter(
        (t) =>
            (layer === 'all' || (t.layer ?? 'other') === layer) &&
            (needle === '' || t.name.toLowerCase().includes(needle)),
    );
    return (
        <AppLayout
            title="Catalog"
            actions={
                <Button variant="outline" onClick={() => router.reload()}>
                    Refresh
                </Button>
            }
        >
            <p className="text-xs text-muted-foreground">Source: {source}</p>
            {error !== null && <ControlPlaneError error={error} />}
            {catalog !== null && (
                <Card>
                    <CardHeader>
                        <CardTitle>
                            Tables <Badge variant="outline">{tables.length}</Badge>
                        </CardTitle>
                        <CardDescription>
                            From the newest dbt run
                            {catalog.run?.generated_at
                                ? ` (${catalog.run.generated_at.slice(0, 16).replace('T', ' ')} UTC)` // to the minute
                                : ''}
                            .{catalog.truncated && ' Only the first 500 tables are listed.'}
                        </CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-3">
                        <div className="flex flex-wrap items-center gap-2">
                            <div role="group" aria-label="Layer" className="flex flex-wrap gap-1">
                                {layers.map((name) => (
                                    <Button
                                        key={name}
                                        size="sm"
                                        variant={layer === name ? 'default' : 'outline'}
                                        aria-pressed={layer === name}
                                        onClick={() => setLayer(name)}
                                        className="capitalize"
                                    >
                                        {name}
                                    </Button>
                                ))}
                            </div>
                            <label className="flex items-center gap-2 text-sm">
                                <span className="sr-only">Filter by name</span>
                                <input
                                    type="search"
                                    value={query}
                                    onChange={(e) => setQuery(e.target.value)}
                                    placeholder="Filter by name"
                                    className="h-8 w-48 rounded-md border border-input bg-background px-2 text-sm"
                                />
                            </label>
                        </div>
                        <Table>
                            <TableHeader>
                                <TableRow>
                                    <TableHead>Name</TableHead>
                                    <TableHead>Layer</TableHead>
                                    <TableHead>Kind</TableHead>
                                    <TableHead className="hidden sm:table-cell">Materialized</TableHead>
                                    <TableHead className="text-right">Upstream</TableHead>
                                    <TableHead className="text-right">Downstream</TableHead>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {shown.length === 0 && (
                                    <TableRow>
                                        <TableCell colSpan={6} className="text-muted-foreground">
                                            No tables match.
                                        </TableCell>
                                    </TableRow>
                                )}
                                {shown.map((t) => (
                                    <TableRow key={t.key}>
                                        <TableCell>
                                            <Link
                                                href={`/lineage?table=${encodeURIComponent(t.key)}`}
                                                className="font-medium underline-offset-4 hover:underline"
                                                title={t.path ?? undefined}
                                            >
                                                {t.name}
                                            </Link>
                                        </TableCell>
                                        <TableCell className="capitalize">{t.layer ?? '—'}</TableCell>
                                        <TableCell>
                                            <Badge variant="secondary">{t.kind ?? '—'}</Badge>
                                        </TableCell>
                                        <TableCell className="hidden sm:table-cell">{t.materialized ?? '—'}</TableCell>
                                        <TableCell className="text-right tabular-nums">{t.upstream.length}</TableCell>
                                        <TableCell className="text-right tabular-nums">{t.downstream.length}</TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </CardContent>
                </Card>
            )}
        </AppLayout>
    );
}
