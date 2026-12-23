// SAMPLE DATA, hand-written for the application frame: what the audit of the
// read-only MCP gateway (GRAND_DESIGN.md, "MCP") could record. No agent made
// these calls; the gateway and its audit log come in a later iteration.
export interface AuditEvent {
    id: string;
    at: string;
    agent: string;
    tool: string;
    input: string;
    decision: 'allowed' | 'denied';
    reason: string;
    rows: number | null;
    ms: number;
}

export const sampleEvents: AuditEvent[] = [
    {
        id: 'a-0012',
        at: '2026-01-05T09:14:02Z',
        agent: 'analyst-assistant',
        tool: 'metrics.query',
        input: 'total_revenue by day, 2025-12-20..2025-12-31',
        decision: 'allowed',
        reason: 'tool on the allowlist; within row bound',
        rows: 12,
        ms: 84,
    },
    {
        id: 'a-0011',
        at: '2026-01-05T09:13:40Z',
        agent: 'analyst-assistant',
        tool: 'catalog.describe',
        input: 'gold.fct_order_items',
        decision: 'allowed',
        reason: 'tool on the allowlist',
        rows: 17,
        ms: 22,
    },
    {
        id: 'a-0010',
        at: '2026-01-05T09:12:55Z',
        agent: 'analyst-assistant',
        tool: 'sql.run',
        input: 'select * from silver.customers',
        decision: 'denied',
        reason: 'tool not on the allowlist (read-only default)',
        rows: null,
        ms: 3,
    },
    {
        id: 'a-0009',
        at: '2026-01-05T08:47:10Z',
        agent: 'docs-bot',
        tool: 'ontology.class',
        input: 'retail#OrderLine',
        decision: 'allowed',
        reason: 'tool on the allowlist',
        rows: 6,
        ms: 41,
    },
    {
        id: 'a-0008',
        at: '2026-01-05T08:46:58Z',
        agent: 'docs-bot',
        tool: 'lineage.upstream',
        input: 'gold.dim_customer_scd2',
        decision: 'allowed',
        reason: 'tool on the allowlist',
        rows: 2,
        ms: 19,
    },
    {
        id: 'a-0007',
        at: '2026-01-05T08:30:21Z',
        agent: 'docs-bot',
        tool: 'ontology.apply',
        input: 'plan p-3 (add class Coupon)',
        decision: 'denied',
        reason: 'write tools are never exposed to agents (ADR-0003)',
        rows: null,
        ms: 2,
    },
    {
        id: 'a-0006',
        at: '2026-01-04T17:05:33Z',
        agent: 'analyst-assistant',
        tool: 'metrics.query',
        input: 'order_count by store, all days',
        decision: 'allowed',
        reason: 'tool on the allowlist; within row bound',
        rows: 4,
        ms: 97,
    },
    {
        id: 'a-0005',
        at: '2026-01-04T17:04:12Z',
        agent: 'analyst-assistant',
        tool: 'metrics.query',
        input: 'gross_revenue by order_id',
        decision: 'denied',
        reason: 'result would exceed the 1000-row bound',
        rows: null,
        ms: 15,
    },
    {
        id: 'a-0004',
        at: '2026-01-04T16:58:47Z',
        agent: 'unknown-client',
        tool: 'catalog.list',
        input: '—',
        decision: 'denied',
        reason: 'no valid client credential',
        rows: null,
        ms: 1,
    },
    {
        id: 'a-0003',
        at: '2026-01-04T16:40:05Z',
        agent: 'analyst-assistant',
        tool: 'catalog.list',
        input: 'layer = gold',
        decision: 'allowed',
        reason: 'tool on the allowlist',
        rows: 6,
        ms: 12,
    },
];
