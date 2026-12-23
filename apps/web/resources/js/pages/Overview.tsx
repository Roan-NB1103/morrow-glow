import { router } from '@inertiajs/react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import DbtRunChart from '@/components/DbtRunChart';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import AppLayout from '@/layouts/AppLayout';

// The Control Plane's GET /api/v1/overview (crates/control-plane, OpenAPI document).
interface Overview {
    environment: string;
    layers: { name: string; tables: number }[];
    dbt: { runs: number; last_run: { key: string; attributes: Record<string, unknown> } | null };
    dlt: { loads: number; pipelines: number; last_load: Record<string, unknown> | null };
    problems: { artifact: string; code: string; dir: string; message: string; source: string }[];
}

interface Props {
    overview: Overview | null;
    error: string | null;
    source: string;
}

export default function OverviewPage({ overview, error, source }: Props) {
    return (
        <AppLayout
            title="Overview"
            actions={
                <Button variant="outline" onClick={() => router.reload()}>
                    Refresh
                </Button>
            }
        >
            <p className="text-xs text-muted-foreground">Source: {source}</p>
            {error !== null && (
                <Card role="alert" className="ring-destructive/40">
                    <CardHeader>
                        <CardTitle>Control Plane unavailable</CardTitle>
                        <CardDescription>{error}</CardDescription>
                    </CardHeader>
                </Card>
            )}
            {overview !== null && (
                <>
                    <section aria-labelledby="layers" className="space-y-2">
                        <h2 id="layers" className="font-medium">
                            Tables per layer <Badge variant="secondary">{overview.environment}</Badge>
                        </h2>
                        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                            {overview.layers.map((layer) => (
                                <li key={layer.name}>
                                    <Card size="sm">
                                        <CardHeader>
                                            <CardDescription className="capitalize">{layer.name}</CardDescription>
                                        </CardHeader>
                                        <CardContent className="text-2xl font-semibold">{layer.tables}</CardContent>
                                    </Card>
                                </li>
                            ))}
                        </ul>
                    </section>
                    <Card>
                        <CardHeader>
                            <CardTitle>Last dbt run</CardTitle>
                            <CardDescription>Results per resource type</CardDescription>
                        </CardHeader>
                        <CardContent>
                            <DbtRunChart results={overview.dbt.last_run?.attributes.results ?? null} />
                        </CardContent>
                    </Card>
                    <Card>
                        <CardHeader>
                            <CardTitle>Runs recorded</CardTitle>
                            <CardDescription>
                                dbt: {overview.dbt.runs} · dlt: {overview.dlt.loads} loads in {overview.dlt.pipelines}{' '}
                                pipeline(s)
                            </CardDescription>
                        </CardHeader>
                    </Card>
                    <Card>
                        <CardHeader>
                            <CardTitle>
                                Problems <Badge variant="outline">{overview.problems.length}</Badge>
                            </CardTitle>
                        </CardHeader>
                        <CardContent>
                            <Table>
                                <TableHeader>
                                    <TableRow>
                                        <TableHead>Source</TableHead>
                                        <TableHead>Code</TableHead>
                                        <TableHead>Message</TableHead>
                                    </TableRow>
                                </TableHeader>
                                <TableBody>
                                    {overview.problems.length === 0 && (
                                        <TableRow>
                                            <TableCell colSpan={3} className="text-muted-foreground">
                                                No problems recorded.
                                            </TableCell>
                                        </TableRow>
                                    )}
                                    {overview.problems.map((problem) => (
                                        <TableRow key={`${problem.source}-${problem.dir}-${problem.code}`}>
                                            <TableCell>{problem.source}</TableCell>
                                            <TableCell>
                                                <Badge variant="destructive">{problem.code}</Badge>
                                            </TableCell>
                                            <TableCell className="whitespace-normal">{problem.message}</TableCell>
                                        </TableRow>
                                    ))}
                                </TableBody>
                            </Table>
                        </CardContent>
                    </Card>
                </>
            )}
        </AppLayout>
    );
}
