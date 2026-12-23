// The Control Plane's GET /api/v1/catalog (crates/control-plane, OpenAPI document).
export interface CatalogTable {
    key: string;
    name: string;
    layer: string | null;
    kind: string | null;
    materialized: string | null;
    path: string | null;
    upstream: string[];
    downstream: string[];
}

export interface Catalog {
    run: { key: string; generated_at: string | null } | null;
    tables: CatalogTable[];
    edges: { from: string; to: string }[];
    truncated: boolean;
}

export interface CatalogProps {
    catalog: Catalog | null;
    error: string | null;
    source: string;
}

/// Every table reachable by following `field` (upstream or downstream) from `start`.
export function reachable(
    tables: Map<string, CatalogTable>,
    start: string,
    field: 'upstream' | 'downstream',
): Set<string> {
    const seen = new Set<string>();
    const queue = [...(tables.get(start)?.[field] ?? [])];
    while (queue.length > 0) {
        const key = queue.pop() as string;
        if (seen.has(key)) continue;
        seen.add(key);
        queue.push(...(tables.get(key)?.[field] ?? []));
    }
    return seen;
}
