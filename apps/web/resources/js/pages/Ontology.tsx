import { router } from '@inertiajs/react';
import { useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import AppLayout from '@/layouts/AppLayout';

// The Control Plane's GET /api/v1/ontology.
interface OntologyClass {
    iri: string;
    name: string;
    label: string | null;
    comment: string | null;
    parents: string[];
    table: string | null;
    check?: MappingCheck;
    check_reason?: string | null;
}
// Checked against the newest dbt run (#111); absent from older Control Planes.
type MappingCheck = 'found' | 'missing' | 'unchecked';
interface CheckCounts {
    found: number;
    missing: number;
    unchecked: number;
}
interface OntologyProperty {
    iri: string;
    name: string;
    kind: 'relation' | 'attribute';
    label: string | null;
    comment: string | null;
    domain: string | null;
    range: string | null;
    column: string | null;
    table?: string | null;
    check?: MappingCheck;
    check_reason?: string | null;
}
interface Ontology {
    engine: { name: string | null; version: string | null } | null;
    ontology: {
        iri: string | null;
        label: string | null;
        version: string | null;
        file: string | null;
        triples: number | null;
    } | null;
    classes: OntologyClass[];
    properties: OntologyProperty[];
    catalog_check?: { run: string | null; tables: CheckCounts; columns: CheckCounts };
    problems: string[];
}

// The reserved status colors, always beside the word.
const CHECK = {
    found: { label: 'in catalog', dot: 'bg-[#0aac23]' },
    missing: { label: 'not in catalog', dot: 'bg-[#dc3c3d]' },
    unchecked: { label: 'unchecked', dot: 'bg-muted-foreground/50' },
} as const;

function Check({ value, reason }: { value?: MappingCheck; reason?: string | null }) {
    if (!value) return null;
    return (
        <span
            className="inline-flex items-center gap-1 text-xs font-normal text-muted-foreground"
            title={reason ?? undefined}
        >
            <span aria-hidden="true" className={`size-2 rounded-full ${CHECK[value].dot}`} />
            {CHECK[value].label}
        </span>
    );
}

const counts = (c: CheckCounts) =>
    [`${c.found} found`, c.missing > 0 && `${c.missing} missing`, c.unchecked > 0 && `${c.unchecked} unchecked`]
        .filter(Boolean)
        .join(', ');

const local = (iri: string | null) => (iri ? (iri.split(/[#/]/).pop() ?? iri) : '—');

// A class tree (rdfs:subClassOf) on the left; the chosen class's description,
// Gold table and properties on the right. Below on a phone.
export default function OntologyPage({
    ontology,
    error,
    source,
}: {
    ontology: Ontology | null;
    error: string | null;
    source: string;
}) {
    const classes = ontology?.classes ?? [];
    const byIri = new Map(classes.map((c) => [c.iri, c]));
    const roots = classes.filter((c) => c.parents.every((p) => !byIri.has(p)));
    const children = (iri: string) => classes.filter((c) => c.parents.includes(iri));
    const [chosen, setChosen] = useState<string | null>(
        classes.find((c) => c.name === 'OrderLine')?.iri ?? classes[0]?.iri ?? null,
    );
    const current = chosen ? byIri.get(chosen) : undefined;
    // The class and its ancestors (rdfs:subClassOf), nearest first: a subclass
    // inherits its ancestors' table and properties.
    const lineage: OntologyClass[] = [];
    for (let c = current; c && !lineage.includes(c); c = c.parents.map((p) => byIri.get(p)).find(Boolean))
        lineage.push(c);
    const tableFrom = lineage.find((c) => c.table);
    const props = lineage.flatMap((c) =>
        (ontology?.properties ?? [])
            .filter((p) => p.domain === c.iri)
            .map((p) => ({ ...p, from: c === current ? null : c })),
    );
    const incoming = (ontology?.properties ?? []).filter((p) => p.kind === 'relation' && p.range === chosen);

    const Tree = ({ items, depth }: { items: OntologyClass[]; depth: number }) => (
        <ul className={depth === 0 ? 'space-y-0.5' : 'mt-0.5 space-y-0.5 border-l pl-3'}>
            {items.map((c) => (
                <li key={c.iri}>
                    <button
                        type="button"
                        onClick={() => setChosen(c.iri)}
                        aria-pressed={c.iri === chosen}
                        className={[
                            'flex w-full items-center justify-between gap-2 rounded-md px-2 py-1 text-left text-sm',
                            c.iri === chosen ? 'bg-muted font-medium' : 'hover:bg-muted/60',
                        ].join(' ')}
                    >
                        <span>{c.label ?? c.name}</span>
                        {c.table && (
                            <span className="inline-flex items-center gap-1 truncate text-xs text-muted-foreground">
                                {c.check === 'missing' && (
                                    <span aria-label="not in catalog" className="size-2 rounded-full bg-[#dc3c3d]" />
                                )}
                                {c.table.replace('gold.', '')}
                            </span>
                        )}
                    </button>
                    {children(c.iri).length > 0 && <Tree items={children(c.iri)} depth={depth + 1} />}
                </li>
            ))}
        </ul>
    );

    return (
        <AppLayout
            title="Ontology"
            actions={
                <Button variant="outline" onClick={() => router.reload()}>
                    Refresh
                </Button>
            }
        >
            <p className="text-xs text-muted-foreground">Source: {source}</p>
            {error !== null && <ControlPlaneError error={error} />}
            {ontology !== null && (
                <>
                    {ontology.problems.map((problem) => (
                        <Card key={problem} role="alert" className="ring-destructive/40">
                            <CardHeader>
                                <CardTitle>Ontology unavailable</CardTitle>
                                <CardDescription>{problem}</CardDescription>
                            </CardHeader>
                        </Card>
                    ))}
                    {ontology.ontology && (
                        <p className="text-sm text-muted-foreground">
                            <span className="font-medium text-foreground">
                                {ontology.ontology.label ?? ontology.ontology.file}
                            </span>
                            {ontology.ontology.version && ` ${ontology.ontology.version}`} · {classes.length} classes,{' '}
                            {ontology.properties.length} properties
                            {ontology.ontology.triples !== null && `, ${ontology.ontology.triples} triples`} · read by{' '}
                            {ontology.engine?.name ?? 'the engine'} {ontology.engine?.version ?? ''}
                        </p>
                    )}
                    {ontology.catalog_check && (
                        <p className="text-sm text-muted-foreground">
                            {ontology.catalog_check.run ? (
                                <>
                                    Mappings checked against the newest dbt run: tables{' '}
                                    {counts(ontology.catalog_check.tables)}; columns{' '}
                                    {counts(ontology.catalog_check.columns)}.
                                </>
                            ) : (
                                'Mappings not checked: no dbt run.'
                            )}
                        </p>
                    )}
                    {classes.length > 0 && (
                        <div className="grid gap-4 lg:grid-cols-[18rem_1fr]">
                            <Card size="sm">
                                <CardHeader>
                                    <CardTitle>Classes</CardTitle>
                                </CardHeader>
                                <CardContent>
                                    <nav aria-label="Classes">
                                        <Tree items={roots} depth={0} />
                                    </nav>
                                </CardContent>
                            </Card>
                            {current && (
                                <Card aria-live="polite">
                                    <CardHeader>
                                        <CardTitle>
                                            {current.label ?? current.name}{' '}
                                            {tableFrom?.table ? (
                                                <>
                                                    <Badge variant="secondary">
                                                        {tableFrom.table}
                                                        {tableFrom !== current &&
                                                            ` (from ${tableFrom.label ?? tableFrom.name})`}
                                                    </Badge>{' '}
                                                    <Check value={tableFrom.check} reason={tableFrom.check_reason} />
                                                </>
                                            ) : (
                                                <Badge variant="outline">no table</Badge>
                                            )}
                                        </CardTitle>
                                        <CardDescription>{current.comment ?? 'No description.'}</CardDescription>
                                        <p className="text-xs break-all text-muted-foreground">{current.iri}</p>
                                    </CardHeader>
                                    <CardContent className="space-y-4">
                                        {current.parents.length > 0 && (
                                            <p className="text-sm">
                                                Subclass of{' '}
                                                {current.parents.map((p) => (
                                                    <Button
                                                        key={p}
                                                        size="sm"
                                                        variant="link"
                                                        className="h-auto p-0"
                                                        onClick={() => setChosen(p)}
                                                    >
                                                        {byIri.get(p)?.label ?? local(p)}
                                                    </Button>
                                                ))}
                                            </p>
                                        )}
                                        <section aria-label="Properties">
                                            <h3 className="mb-1 text-sm font-medium">Properties ({props.length})</h3>
                                            {props.length === 0 ? (
                                                <p className="text-sm text-muted-foreground">
                                                    None declared on this class or its parents.
                                                </p>
                                            ) : (
                                                <ul className="divide-y rounded-md border">
                                                    {props.map((p) => (
                                                        <li
                                                            key={p.iri}
                                                            className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-3 py-2 text-sm"
                                                        >
                                                            <span>
                                                                <span className="font-medium">{p.label ?? p.name}</span>{' '}
                                                                <Badge variant="outline">{p.kind}</Badge>
                                                                {p.from && (
                                                                    <span className="text-xs text-muted-foreground">
                                                                        {' '}
                                                                        from {p.from.label ?? p.from.name}
                                                                    </span>
                                                                )}
                                                            </span>
                                                            <span className="text-muted-foreground">
                                                                {p.kind === 'relation' &&
                                                                p.range &&
                                                                byIri.has(p.range) ? (
                                                                    <Button
                                                                        size="sm"
                                                                        variant="link"
                                                                        className="h-auto p-0"
                                                                        onClick={() => setChosen(p.range)}
                                                                    >
                                                                        → {byIri.get(p.range)?.label ?? local(p.range)}
                                                                    </Button>
                                                                ) : (
                                                                    local(p.range)
                                                                )}
                                                                {p.column && (
                                                                    <code className="ml-2 text-xs">{p.column}</code>
                                                                )}{' '}
                                                                <Check value={p.check} reason={p.check_reason} />
                                                            </span>
                                                            {p.check && p.check !== 'found' && p.check_reason && (
                                                                <span className="w-full text-xs text-muted-foreground">
                                                                    {p.check_reason}
                                                                    {p.table && ` (${p.table})`}
                                                                </span>
                                                            )}
                                                        </li>
                                                    ))}
                                                </ul>
                                            )}
                                        </section>
                                        {incoming.length > 0 && (
                                            <section aria-label="Referenced by">
                                                <h3 className="mb-1 text-sm font-medium">Referenced by</h3>
                                                <ul className="flex flex-wrap gap-1">
                                                    {incoming.map((p) => (
                                                        <li key={p.iri}>
                                                            <Button
                                                                size="sm"
                                                                variant="outline"
                                                                onClick={() => setChosen(p.domain)}
                                                            >
                                                                {byIri.get(p.domain ?? '')?.label ?? local(p.domain)} ·{' '}
                                                                {p.label ?? p.name}
                                                            </Button>
                                                        </li>
                                                    ))}
                                                </ul>
                                            </section>
                                        )}
                                    </CardContent>
                                </Card>
                            )}
                        </div>
                    )}
                </>
            )}
        </AppLayout>
    );
}
