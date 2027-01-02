import { router } from '@inertiajs/react';
import { useMemo, useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import OntologyGraph, { type GraphEdge, type GraphNode } from '@/components/OntologyGraph';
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
    // Reasoning, quality checks and SHACL (absent from older Control Planes).
    reasoning?: {
        profile: string;
        inferred_count: number | null;
        fixpoint_reached: boolean | null;
        error: string | null;
    } | null;
    inferred?: { subject: string; predicate: string; object: string }[];
    findings?: Finding[];
    validation?: {
        shapes: string;
        conforms: boolean | null;
        focus_nodes: number | null;
        violations: number | null;
        error: string | null;
    } | null;
    problems: string[];
}
interface Finding {
    source: 'lint' | 'enforce' | 'shacl' | 'catalog';
    severity: string;
    rule: string;
    entity: string | null;
    message: string;
}
const RDFS = 'http://www.w3.org/2000/01/rdf-schema#';
const SOURCE_LABEL: Record<Finding['source'], string> = {
    catalog: 'Catalog check',
    shacl: 'SHACL rules',
    lint: 'Quality checks',
    enforce: 'Design patterns',
};
// Reserved status colors, always beside a word.
const SEVERITY_DOT = (severity: string) =>
    severity === 'violation' || severity === 'error'
        ? 'bg-destructive'
        : severity === 'warning'
          ? 'bg-warning'
          : 'bg-muted-foreground/50';

// The reserved status colors, always beside the word.
const CHECK = {
    found: { label: 'in catalog', dot: 'bg-success' },
    missing: { label: 'not in catalog', dot: 'bg-destructive' },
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

// The ontology workspace: a force-directed graph of the classes, their
// attributes and relations on the left; on the right an inspector for the
// chosen class or attribute, and the class tree (rdfs:subClassOf) as the
// graph's text alternative. Stacked on a phone.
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
    const properties = ontology?.properties ?? [];
    const propByIri = new Map(properties.map((p) => [p.iri, p]));
    const [chosen, setChosenRaw] = useState<string | null>(
        classes.find((c) => c.name === 'OrderLine')?.iri ?? classes[0]?.iri ?? null,
    );
    const [tab, setTab] = useState<'inspector' | 'findings' | 'classes'>('inspector');
    const [showInferred, setShowInferred] = useState(true);
    const [showAttributes, setShowAttributes] = useState(true);
    const [query, setQuery] = useState('');
    const setChosen = (iri: string | null) => {
        setChosenRaw(iri);
        setTab('inspector');
    };
    // An attribute node selects its property; the inspector shows its class.
    const chosenProperty = chosen ? propByIri.get(chosen) : undefined;
    const current = chosen ? (byIri.get(chosen) ?? byIri.get(chosenProperty?.domain ?? '')) : undefined;

    // Every finding in one list: the engine's, then the catalog check's.
    const findings: Finding[] = useMemo(
        () => [
            ...classes
                .filter((c) => c.check === 'missing')
                .map((c) => ({
                    source: 'catalog' as const,
                    severity: 'violation',
                    rule: 'table',
                    entity: c.iri,
                    message: `${c.table} is not in the newest dbt run.`,
                })),
            ...properties
                .filter((p) => p.check === 'missing')
                .map((p) => ({
                    source: 'catalog' as const,
                    severity: 'violation',
                    rule: 'column',
                    entity: p.iri,
                    message: p.check_reason ?? `${p.column} is not declared on ${p.table}.`,
                })),
            ...(ontology?.findings ?? []),
        ],
        [classes, properties, ontology?.findings],
    );
    // The worst finding per entity, for the graph's rings.
    const issueOf = useMemo(() => {
        const out = new Map<string, 'violation' | 'warning'>();
        for (const f of findings) {
            if (!f.entity) continue;
            const s =
                f.severity === 'violation' || f.severity === 'error'
                    ? 'violation'
                    : f.severity === 'warning'
                      ? 'warning'
                      : null;
            if (s && out.get(f.entity) !== 'violation') out.set(f.entity, s);
        }
        return out;
    }, [findings]);
    const graph = useMemo(() => {
        const ids = new Set(classes.map((c) => c.iri));
        const edges: GraphEdge[] = [];
        for (const c of classes)
            for (const parent of c.parents)
                if (ids.has(parent))
                    edges.push({
                        id: `sub:${c.iri}>${parent}`,
                        kind: 'subclass',
                        source: c.iri,
                        target: parent,
                        label: null,
                    });
        for (const p of properties) {
            if (!p.domain || !ids.has(p.domain)) continue;
            if (p.kind === 'relation' && p.range && ids.has(p.range))
                edges.push({
                    id: p.iri,
                    kind: 'relation',
                    source: p.domain,
                    target: p.range,
                    label: p.label ?? p.name,
                });
            else if (p.kind === 'attribute' && showAttributes)
                edges.push({ id: `attr:${p.iri}`, kind: 'attribute', source: p.domain, target: p.iri, label: null });
        }
        // Inferred edges between nodes already drawn: a subclass link, or a
        // relation's domain or range widened by the reasoner.
        if (showInferred)
            for (const [i, x] of (ontology?.inferred ?? []).entries()) {
                const prop = propByIri.get(x.subject);
                const id = `inf:${i}`;
                if (x.predicate === `${RDFS}subClassOf` && ids.has(x.subject) && ids.has(x.object))
                    edges.push({
                        id,
                        kind: 'subclass',
                        source: x.subject,
                        target: x.object,
                        label: null,
                        inferred: true,
                    });
                else if (
                    prop?.kind === 'relation' &&
                    x.predicate === `${RDFS}range` &&
                    prop.domain &&
                    ids.has(prop.domain) &&
                    ids.has(x.object)
                )
                    edges.push({
                        id,
                        kind: 'relation',
                        source: prop.domain,
                        target: x.object,
                        label: prop.label ?? prop.name,
                        inferred: true,
                    });
                else if (
                    prop?.kind === 'relation' &&
                    x.predicate === `${RDFS}domain` &&
                    prop.range &&
                    ids.has(prop.range) &&
                    ids.has(x.object)
                )
                    edges.push({
                        id,
                        kind: 'relation',
                        source: x.object,
                        target: prop.range,
                        label: prop.label ?? prop.name,
                        inferred: true,
                    });
            }
        const degree = new Map<string, number>();
        for (const e of edges) for (const id of [e.source, e.target]) degree.set(id, (degree.get(id) ?? 0) + 1);
        const nodes: GraphNode[] = [
            ...classes.map((c) => ({
                id: c.iri,
                kind: 'class' as const,
                label: c.label ?? c.name,
                detail: c.table,
                check: c.table ? c.check : undefined,
                issue: issueOf.get(c.iri),
                weight: degree.get(c.iri) ?? 0,
            })),
            ...(showAttributes
                ? properties
                      .filter((p) => p.kind === 'attribute' && p.domain && ids.has(p.domain))
                      .map((p) => ({
                          id: p.iri,
                          kind: 'attribute' as const,
                          label: p.label ?? p.name,
                          detail: p.column,
                          check: p.check,
                          issue: issueOf.get(p.iri),
                          weight: 1,
                      }))
                : []),
        ];
        return { nodes, edges };
    }, [classes, properties, showAttributes, showInferred, ontology?.inferred, issueOf]);
    const nameOf = (iri: string | null) =>
        iri ? (byIri.get(iri)?.label ?? propByIri.get(iri)?.label ?? local(iri)) : '—';
    const matches = query.trim()
        ? graph.nodes.filter((n) => n.label.toLowerCase().includes(query.trim().toLowerCase())).slice(0, 8) // suggestions at most
        : [];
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
                                    <span aria-label="not in catalog" className="size-2 rounded-full bg-destructive" />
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
                        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_26rem]">
                            <Card size="sm" className="gap-0 overflow-hidden py-0">
                                <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
                                    <div className="relative">
                                        <input
                                            type="search"
                                            value={query}
                                            onChange={(e) => setQuery(e.target.value)}
                                            onKeyDown={(e) => {
                                                if (e.key === 'Enter' && matches[0]) {
                                                    setChosen(matches[0].id);
                                                    setQuery('');
                                                }
                                            }}
                                            placeholder="Find a class or attribute"
                                            aria-label="Find a class or attribute"
                                            className="h-8 w-56 rounded-md border bg-background px-2 text-sm"
                                        />
                                        {matches.length > 0 && (
                                            <ul className="absolute z-20 mt-1 w-64 rounded-md border bg-popover p-1 text-sm shadow-md">
                                                {matches.map((m) => (
                                                    <li key={m.id}>
                                                        <button
                                                            type="button"
                                                            className="flex w-full justify-between gap-2 rounded px-2 py-1 text-left hover:bg-muted"
                                                            onClick={() => {
                                                                setChosen(m.id);
                                                                setQuery('');
                                                            }}
                                                        >
                                                            <span>{m.label}</span>
                                                            <span className="text-xs text-muted-foreground">
                                                                {m.kind}
                                                            </span>
                                                        </button>
                                                    </li>
                                                ))}
                                            </ul>
                                        )}
                                    </div>
                                    <label className="flex items-center gap-1.5 text-sm">
                                        <input
                                            type="checkbox"
                                            checked={showAttributes}
                                            onChange={(e) => setShowAttributes(e.target.checked)}
                                        />
                                        Attributes
                                    </label>
                                    <label className="flex items-center gap-1.5 text-sm">
                                        <input
                                            type="checkbox"
                                            checked={showInferred}
                                            onChange={(e) => setShowInferred(e.target.checked)}
                                        />
                                        Inferred
                                    </label>
                                    <span className="ml-auto text-xs text-muted-foreground">
                                        {graph.nodes.length} nodes · {graph.edges.length} edges · drag to move, wheel to
                                        zoom
                                    </span>
                                </div>
                                <div className="h-[55vh] min-h-80 lg:h-[calc(100vh-18rem)]">
                                    <OntologyGraph
                                        nodes={graph.nodes}
                                        edges={graph.edges}
                                        selected={chosen}
                                        onSelect={setChosen}
                                    />
                                </div>
                            </Card>
                            <div className="flex min-w-0 flex-col gap-2">
                                <div
                                    role="tablist"
                                    aria-label="Side panel"
                                    className="flex gap-1 rounded-lg bg-muted p-1"
                                >
                                    {(
                                        [
                                            ['inspector', 'Inspector'],
                                            ['findings', `Findings (${findings.length})`],
                                            ['classes', `Classes (${classes.length})`],
                                        ] as const
                                    ).map(([id, text]) => (
                                        <button
                                            key={id}
                                            type="button"
                                            role="tab"
                                            aria-selected={tab === id}
                                            onClick={() => setTab(id)}
                                            className={[
                                                'flex-1 rounded-md px-3 py-1 text-sm',
                                                tab === id
                                                    ? 'bg-background font-medium shadow-sm'
                                                    : 'text-muted-foreground',
                                            ].join(' ')}
                                        >
                                            {text}
                                        </button>
                                    ))}
                                </div>
                                {tab === 'findings' && (
                                    <Card size="sm">
                                        <CardContent className="space-y-4">
                                            <p className="text-sm text-muted-foreground">
                                                {ontology.validation
                                                    ? ontology.validation.conforms === true
                                                        ? `Conforms to ${ontology.validation.shapes}.`
                                                        : `${ontology.validation.violations ?? '?'} violations of ${ontology.validation.shapes} on ${ontology.validation.focus_nodes ?? '?'} checked nodes.`
                                                    : 'No SHACL shapes beside the ontology.'}{' '}
                                                {ontology.reasoning &&
                                                    `${ontology.reasoning.profile.toUpperCase()} reasoning: ${ontology.reasoning.inferred_count ?? 0} inferred${ontology.reasoning.fixpoint_reached ? '' : ' (no fixpoint)'}.`}
                                            </p>
                                            {findings.length === 0 && <p className="text-sm">No findings.</p>}
                                            {(['catalog', 'shacl', 'lint', 'enforce'] as const).map((source) => {
                                                const list = findings.filter((f) => f.source === source);
                                                if (list.length === 0) return null;
                                                return (
                                                    <section key={source} aria-label={SOURCE_LABEL[source]}>
                                                        <h3 className="mb-1 text-sm font-medium">
                                                            {SOURCE_LABEL[source]} ({list.length})
                                                        </h3>
                                                        <ul className="divide-y rounded-md border">
                                                            {list.map((f, i) => (
                                                                <li key={i} className="px-3 py-2 text-sm">
                                                                    <span className="flex items-center gap-2">
                                                                        <span
                                                                            aria-hidden="true"
                                                                            className={`size-2 shrink-0 rounded-full ${SEVERITY_DOT(f.severity)}`}
                                                                        />
                                                                        <span className="text-xs text-muted-foreground">
                                                                            {f.severity}
                                                                        </span>
                                                                        {f.entity &&
                                                                        (byIri.has(f.entity) ||
                                                                            propByIri.has(f.entity)) ? (
                                                                            <Button
                                                                                size="sm"
                                                                                variant="link"
                                                                                className="h-auto p-0"
                                                                                onClick={() => setChosen(f.entity)}
                                                                            >
                                                                                {nameOf(f.entity)}
                                                                            </Button>
                                                                        ) : (
                                                                            <span className="font-medium">
                                                                                {nameOf(f.entity)}
                                                                            </span>
                                                                        )}
                                                                        <code className="ml-auto text-xs text-muted-foreground">
                                                                            {f.rule}
                                                                        </code>
                                                                    </span>
                                                                    <span className="mt-0.5 block text-muted-foreground">
                                                                        {f.message.replace(
                                                                            /<([^>]+)>/g,
                                                                            (_, iri: string) => nameOf(iri),
                                                                        )}
                                                                    </span>
                                                                </li>
                                                            ))}
                                                        </ul>
                                                    </section>
                                                );
                                            })}
                                            {(ontology.inferred ?? []).length > 0 && (
                                                <section aria-label="Inferred">
                                                    <h3 className="mb-1 text-sm font-medium">
                                                        Inferred ({ontology.inferred!.length})
                                                    </h3>
                                                    <ul className="divide-y rounded-md border">
                                                        {ontology.inferred!.map((x, i) => (
                                                            <li
                                                                key={i}
                                                                className="flex flex-wrap items-baseline gap-x-1.5 px-3 py-2 text-sm"
                                                            >
                                                                <span
                                                                    aria-hidden="true"
                                                                    className="size-2 self-center rounded-full bg-success"
                                                                />
                                                                <span className="font-medium">{nameOf(x.subject)}</span>
                                                                <code className="text-xs text-muted-foreground">
                                                                    {local(x.predicate)}
                                                                </code>
                                                                <span className="font-medium">{nameOf(x.object)}</span>
                                                            </li>
                                                        ))}
                                                    </ul>
                                                </section>
                                            )}
                                        </CardContent>
                                    </Card>
                                )}
                                {tab === 'classes' && (
                                    <Card size="sm">
                                        <CardContent>
                                            <nav aria-label="Classes">
                                                <Tree items={roots} depth={0} />
                                            </nav>
                                        </CardContent>
                                    </Card>
                                )}
                                {tab === 'inspector' && chosenProperty && (
                                    <Card size="sm">
                                        <CardHeader>
                                            <CardTitle>
                                                {chosenProperty.label ?? chosenProperty.name}{' '}
                                                <Badge variant="outline">{chosenProperty.kind}</Badge>
                                            </CardTitle>
                                            <CardDescription>
                                                {chosenProperty.comment ?? 'No description.'}
                                            </CardDescription>
                                            <p className="text-xs break-all text-muted-foreground">
                                                {chosenProperty.iri}
                                            </p>
                                        </CardHeader>
                                        <CardContent className="space-y-1 text-sm">
                                            <p>
                                                Type <code className="text-xs">{local(chosenProperty.range)}</code>
                                                {chosenProperty.column && (
                                                    <>
                                                        {' '}
                                                        · column{' '}
                                                        <code className="text-xs">{chosenProperty.column}</code>
                                                        {chosenProperty.table && (
                                                            <span className="text-muted-foreground">
                                                                {' '}
                                                                in {chosenProperty.table}
                                                            </span>
                                                        )}
                                                    </>
                                                )}{' '}
                                                <Check
                                                    value={chosenProperty.check}
                                                    reason={chosenProperty.check_reason}
                                                />
                                            </p>
                                            {chosenProperty.check &&
                                                chosenProperty.check !== 'found' &&
                                                chosenProperty.check_reason && (
                                                    <p className="text-xs text-muted-foreground">
                                                        {chosenProperty.check_reason}
                                                    </p>
                                                )}
                                        </CardContent>
                                    </Card>
                                )}
                                {tab === 'inspector' && current && (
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
                                                        <Check
                                                            value={tableFrom.check}
                                                            reason={tableFrom.check_reason}
                                                        />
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
                                                <h3 className="mb-1 text-sm font-medium">
                                                    Properties ({props.length})
                                                </h3>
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
                                                                    <span className="font-medium">
                                                                        {p.label ?? p.name}
                                                                    </span>{' '}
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
                                                                            →{' '}
                                                                            {byIri.get(p.range)?.label ??
                                                                                local(p.range)}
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
                                                                    {byIri.get(p.domain ?? '')?.label ??
                                                                        local(p.domain)}{' '}
                                                                    · {p.label ?? p.name}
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
                        </div>
                    )}
                </>
            )}
        </AppLayout>
    );
}
