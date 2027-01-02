import {
    forceCenter,
    forceCollide,
    forceLink,
    forceManyBody,
    forceSimulation,
    forceX,
    forceY,
    type Simulation,
    type SimulationLinkDatum,
    type SimulationNodeDatum,
} from 'd3-force';
import { useEffect, useMemo, useRef, useState } from 'react';

// A force-directed view of an ontology: classes and their attributes as
// nodes; subclass links, relations and attribute links as edges. Drawn as
// the project's own SVG; d3-force only computes positions. Pan by dragging
// the background, zoom with the wheel or the buttons, drag a node to move it,
// click (or Enter) to select. Colors: the validated default palette's dark
// steps (class blue, attribute orange); a node with findings gets a ring in
// the reserved status colors (critical red for a violation, warning amber),
// named in the legend and listed in the Findings panel.

export type GraphCheck = 'found' | 'missing' | 'unchecked';
export interface GraphNode {
    id: string;
    kind: 'class' | 'attribute';
    label: string;
    detail: string | null; // the Gold table of a class, the column of an attribute
    check?: GraphCheck;
    issue?: 'violation' | 'warning'; // the worst finding on this node
    weight: number; // number of edges, for the node size
}
export interface GraphEdge {
    id: string;
    kind: 'subclass' | 'relation' | 'attribute';
    source: string;
    target: string;
    label: string | null;
    inferred?: boolean; // reserved for the reasoner's derived edges (B2)
}

type SimNode = GraphNode & SimulationNodeDatum;
type SimEdge = Omit<GraphEdge, 'source' | 'target'> & SimulationLinkDatum<SimNode>;

// brand/brand.css, the dark values: the graph is dark in both themes.
export const GRAPH_COLORS = {
    surface: '#0b1422',
    class: '#16afc2',
    attribute: '#f26a33',
    edge: '#8a9eb3',
    inferred: '#4caf50',
    found: '#20d6c5',
    missing: '#ff8088',
    violation: '#ff8088',
    warning: '#f2c14e',
    text: '#f4f7fa',
    muted: '#b4c2d0',
} as const;

// The layout and look of each kind of node and edge, tuned by eye on the demo
// ontology (about 20 classes): classes push each other apart harder and keep
// more room than attributes; a subclass sits closer to its parent than a
// relation's ends do.
const NODE_LOOK = {
    class: { charge: -700, gap: 22, fontSize: 13, fontWeight: 600 },
    attribute: { charge: -140, gap: 14, fontSize: 10, fontWeight: 400 },
} as const;
const LINK_DISTANCE = { attribute: 62, subclass: 90, relation: 150 } as const;

const radius = (n: GraphNode) => (n.kind === 'class' ? 9 + Math.min(n.weight, 10) * 1.2 : 5);

interface View {
    x: number;
    y: number;
    k: number;
}

export default function OntologyGraph({
    nodes,
    edges,
    selected,
    onSelect,
}: {
    nodes: GraphNode[];
    edges: GraphEdge[];
    selected: string | null;
    onSelect: (id: string) => void;
}) {
    const wrap = useRef<HTMLDivElement>(null);
    const svg = useRef<SVGSVGElement>(null);
    const [size, setSize] = useState({ w: 800, h: 600 });
    const [view, setView] = useState<View>({ x: 0, y: 0, k: 1 });
    const [, setFrame] = useState(0);
    const [hover, setHover] = useState<string | null>(null);
    const sim = useRef<Simulation<SimNode, SimEdge> | null>(null);
    const drag = useRef<
        | { mode: 'pan'; x0: number; y0: number; v: View; moved: boolean }
        | { mode: 'node'; node: SimNode; moved: boolean }
        | null
    >(null);

    // The simulation's own copies, rebuilt when the graph changes; positions
    // of nodes that stay are kept.
    const data = useMemo(() => {
        const old = new Map((sim.current?.nodes() ?? []).map((n) => [n.id, n]));
        const simNodes: SimNode[] = nodes.map((n) => {
            const before = old.get(n.id);
            return { ...n, x: before?.x, y: before?.y };
        });
        const ids = new Set(simNodes.map((n) => n.id));
        const simEdges: SimEdge[] = edges.filter((e) => ids.has(e.source) && ids.has(e.target)).map((e) => ({ ...e }));
        return { simNodes, simEdges };
    }, [nodes, edges]);

    useEffect(() => {
        const el = wrap.current;
        if (!el) return;
        const observer = new ResizeObserver(([entry]) =>
            setSize({ w: entry.contentRect.width, h: entry.contentRect.height }),
        );
        observer.observe(el);
        return () => observer.disconnect();
    }, []);

    useEffect(() => {
        const { simNodes, simEdges } = data;
        const simulation = forceSimulation<SimNode>(simNodes)
            .force(
                'link',
                forceLink<SimNode, SimEdge>(simEdges)
                    .id((n) => n.id)
                    .distance((e) => LINK_DISTANCE[e.kind])
                    .strength((e) => (e.inferred ? 0.05 : e.kind === 'attribute' ? 0.9 : 0.5)),
            )
            .force(
                'charge',
                forceManyBody<SimNode>().strength((n) => NODE_LOOK[n.kind].charge),
            )
            .force(
                'collide',
                forceCollide<SimNode>((n) => radius(n) + NODE_LOOK[n.kind].gap),
            )
            .force('center', forceCenter(0, 0))
            .force('x', forceX(0).strength(0.03))
            .force('y', forceY(0).strength(0.03))
            .stop();
        // Settle before the first paint, so that the graph does not fly in.
        const fresh = simNodes.some((n) => n.x === undefined);
        simulation.tick(fresh ? 300 : 60); // ticks: a full layout, or a short settle after a change
        simulation.on('tick', () => setFrame((f) => f + 1));
        sim.current = simulation;
        setFrame((f) => f + 1);
        return () => {
            simulation.stop();
        };
    }, [data]);

    // Fit the whole graph into the view.
    const fit = () => {
        const ns = sim.current?.nodes() ?? [];
        if (ns.length === 0) return;
        const xs = ns.map((n) => n.x ?? 0);
        const ys = ns.map((n) => n.y ?? 0);
        const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
        const pad = 60;
        const k = Math.min(2, Math.max(0.2, Math.min(size.w / (x1 - x0 + pad * 2), size.h / (y1 - y0 + pad * 2))));
        setView({ k, x: size.w / 2 - ((x0 + x1) / 2) * k, y: size.h / 2 - ((y0 + y1) / 2) * k });
    };
    const fitted = useRef(false);
    useEffect(() => {
        if (!fitted.current && size.w > 0 && (sim.current?.nodes().length ?? 0) > 0) {
            fitted.current = true;
            fit();
        }
    });

    const zoomAt = (factor: number, cx = size.w / 2, cy = size.h / 2) =>
        setView((v) => {
            const k = Math.min(4, Math.max(0.2, v.k * factor));
            return { k, x: cx - ((cx - v.x) * k) / v.k, y: cy - ((cy - v.y) * k) / v.k };
        });

    // A wheel listener that may prevent the page from scrolling.
    useEffect(() => {
        const el = svg.current;
        if (!el) return;
        const wheel = (e: WheelEvent) => {
            e.preventDefault();
            const r = el.getBoundingClientRect();
            zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
        };
        el.addEventListener('wheel', wheel, { passive: false });
        return () => el.removeEventListener('wheel', wheel);
    });

    const toGraph = (clientX: number, clientY: number) => {
        const r = svg.current!.getBoundingClientRect();
        return { x: (clientX - r.left - view.x) / view.k, y: (clientY - r.top - view.y) / view.k };
    };
    const onPointerDown = (e: React.PointerEvent, node?: SimNode) => {
        if (e.button !== 0) return;
        (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
        e.stopPropagation();
        drag.current = node
            ? { mode: 'node', node, moved: false }
            : { mode: 'pan', x0: e.clientX, y0: e.clientY, v: view, moved: false };
    };
    const onPointerMove = (e: React.PointerEvent) => {
        const d = drag.current;
        if (!d) return;
        if (d.mode === 'pan') {
            const dx = e.clientX - d.x0;
            const dy = e.clientY - d.y0;
            if (Math.abs(dx) + Math.abs(dy) > 3) d.moved = true;
            setView({ ...d.v, x: d.v.x + dx, y: d.v.y + dy });
        } else {
            const p = toGraph(e.clientX, e.clientY);
            if (!d.moved) sim.current?.alphaTarget(0.25).restart();
            d.moved = true;
            d.node.fx = p.x;
            d.node.fy = p.y;
        }
    };
    const onPointerUp = () => {
        const d = drag.current;
        drag.current = null;
        if (d?.mode === 'node') {
            if (d.moved) {
                sim.current?.alphaTarget(0);
                d.node.fx = null;
                d.node.fy = null;
            } else onSelect(d.node.id);
        }
    };

    const simNodes = sim.current?.nodes() ?? [];
    const simEdges =
        (sim.current?.force('link') as ReturnType<typeof forceLink<SimNode, SimEdge>> | undefined)?.links() ?? [];
    const focus = hover ?? selected;
    const near = new Set<string>();
    if (focus) {
        near.add(focus);
        for (const e of simEdges) {
            const s = (e.source as SimNode).id;
            const t = (e.target as SimNode).id;
            if (s === focus) near.add(t);
            if (t === focus) near.add(s);
        }
    }
    const dim = (id: string) => (focus === null || near.has(id) ? 1 : hover ? 0.18 : 0.55);
    const hovered = hover ? simNodes.find((n) => n.id === hover) : undefined;

    return (
        <div ref={wrap} className="relative h-full w-full overflow-hidden" style={{ background: GRAPH_COLORS.surface }}>
            <svg
                ref={svg}
                width={size.w}
                height={size.h}
                role="img"
                aria-label="Ontology graph: classes, their attributes and the relations between them"
                className="touch-none select-none"
                style={{ cursor: drag.current?.mode === 'pan' ? 'grabbing' : 'grab' }}
                onPointerDown={(e) => onPointerDown(e)}
                onPointerMove={onPointerMove}
                onPointerUp={onPointerUp}
                onPointerCancel={onPointerUp}
            >
                <defs>
                    {(['edge', 'inferred'] as const).map((c) => (
                        <marker
                            key={c}
                            id={`mg-arrow-${c}`}
                            viewBox="0 0 10 10"
                            refX="10"
                            refY="5"
                            markerWidth="7"
                            markerHeight="7"
                            orient="auto-start-reverse"
                        >
                            <path d="M0,0 L10,5 L0,10 z" fill={GRAPH_COLORS[c]} />
                        </marker>
                    ))}
                    {/* UML generalization: a hollow triangle at the parent. */}
                    <marker
                        id="mg-arrow-subclass"
                        viewBox="0 0 12 12"
                        refX="12"
                        refY="6"
                        markerWidth="10"
                        markerHeight="10"
                        orient="auto"
                    >
                        <path d="M0,0 L12,6 L0,12 z" fill={GRAPH_COLORS.surface} stroke={GRAPH_COLORS.edge} />
                    </marker>
                </defs>
                <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
                    {simEdges.map((e) => {
                        const s = e.source as SimNode;
                        const t = e.target as SimNode;
                        const dx = (t.x ?? 0) - (s.x ?? 0);
                        const dy = (t.y ?? 0) - (s.y ?? 0);
                        const len = Math.hypot(dx, dy) || 1;
                        const [ux, uy] = [dx / len, dy / len];
                        const x1 = (s.x ?? 0) + ux * radius(s);
                        const y1 = (s.y ?? 0) + uy * radius(s);
                        const x2 = (t.x ?? 0) - ux * (radius(t) + 2);
                        const y2 = (t.y ?? 0) - uy * (radius(t) + 2);
                        const color = e.inferred ? GRAPH_COLORS.inferred : GRAPH_COLORS.edge;
                        const on =
                            focus !== null && near.has(s.id) && near.has(t.id) && (s.id === focus || t.id === focus);
                        const opacity = focus === null ? 0.75 : on ? 1 : hover ? 0.12 : 0.4;
                        return (
                            <g key={e.id} opacity={opacity}>
                                <line
                                    x1={x1}
                                    y1={y1}
                                    x2={x2}
                                    y2={y2}
                                    stroke={color}
                                    strokeWidth={e.kind === 'attribute' ? 1 : on ? 2 : 1.5} // px: thicker when focused
                                    strokeDasharray={
                                        e.kind === 'subclass' ? '5 4' : e.kind === 'attribute' ? '2 3' : undefined
                                    }
                                    markerEnd={
                                        e.kind === 'subclass'
                                            ? 'url(#mg-arrow-subclass)'
                                            : e.kind === 'relation'
                                              ? `url(#mg-arrow-${e.inferred ? 'inferred' : 'edge'})`
                                              : undefined
                                    }
                                />
                                {e.kind === 'relation' && e.label && (
                                    <text
                                        x={(x1 + x2) / 2} // the edge's midpoint
                                        y={(y1 + y2) / 2 - 4} // 4 px above it
                                        textAnchor="middle"
                                        fontSize={10}
                                        fill={GRAPH_COLORS.muted}
                                        paintOrder="stroke"
                                        stroke={GRAPH_COLORS.surface}
                                        strokeWidth={3}
                                    >
                                        {e.label}
                                    </text>
                                )}
                            </g>
                        );
                    })}
                    {simNodes.map((n) => {
                        const r = radius(n);
                        const isSel = n.id === selected;
                        const showLabel = n.kind === 'class' || view.k >= 1.1 || near.has(n.id);
                        return (
                            <g
                                key={n.id}
                                transform={`translate(${n.x ?? 0},${n.y ?? 0})`}
                                opacity={dim(n.id)}
                                role="button"
                                tabIndex={n.kind === 'class' ? 0 : -1}
                                aria-label={`${n.kind} ${n.label}${n.detail ? `, ${n.detail}` : ''}`}
                                aria-pressed={isSel}
                                style={{ cursor: 'pointer', outline: 'none' }}
                                onPointerDown={(e) => onPointerDown(e, n)}
                                onPointerEnter={() => setHover(n.id)}
                                onPointerLeave={() => setHover((h) => (h === n.id ? null : h))}
                                onFocus={() => setHover(n.id)}
                                onBlur={() => setHover((h) => (h === n.id ? null : h))}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter' || e.key === ' ') {
                                        e.preventDefault();
                                        onSelect(n.id);
                                    }
                                }}
                            >
                                <circle
                                    r={r + 8} // a hit target 8 px larger than the mark
                                    fill="transparent"
                                />
                                {n.issue && (
                                    <circle r={r + 4} fill="none" stroke={GRAPH_COLORS[n.issue]} strokeWidth={2} /> // a ring 4 px out
                                )}
                                <circle
                                    r={r}
                                    fill={n.kind === 'class' ? GRAPH_COLORS.class : GRAPH_COLORS.attribute}
                                    stroke={isSel ? '#ffffff' : GRAPH_COLORS.surface}
                                    strokeWidth={isSel ? 3 : 2} // px: thicker when selected
                                />
                                {showLabel && (
                                    <text
                                        y={r + (n.issue ? 18 : 14)} // px below the mark, clear of its ring
                                        textAnchor="middle"
                                        fontSize={NODE_LOOK[n.kind].fontSize}
                                        fontWeight={NODE_LOOK[n.kind].fontWeight}
                                        fill={n.kind === 'class' ? GRAPH_COLORS.text : GRAPH_COLORS.muted}
                                        paintOrder="stroke"
                                        stroke={GRAPH_COLORS.surface}
                                        strokeWidth={3}
                                    >
                                        {n.label}
                                    </text>
                                )}
                            </g>
                        );
                    })}
                </g>
            </svg>

            {hovered && (
                <div
                    role="tooltip"
                    className="pointer-events-none absolute z-10 max-w-64 rounded-md border border-white/10 bg-[#16263b]/95 px-2.5 py-1.5 text-xs text-neutral-100 shadow-lg"
                    style={{
                        // 14 px right of and above the pointer, kept inside the canvas
                        // (200 px: room for the tooltip's text; 4 px from the top edge).
                        left: Math.min(size.w - 200, (hovered.x ?? 0) * view.k + view.x + 14), // px
                        top: Math.max(4, (hovered.y ?? 0) * view.k + view.y - 14), // px
                    }}
                >
                    <div className="font-medium">{hovered.label}</div>
                    <div className="text-neutral-400">
                        {hovered.kind}
                        {hovered.detail && ` · ${hovered.detail}`}
                        {hovered.check &&
                            ` · ${hovered.check === 'found' ? 'in catalog' : hovered.check === 'missing' ? 'not in catalog' : 'unchecked'}`}
                    </div>
                </div>
            )}

            <div className="absolute top-2 right-2 flex gap-1">
                {[
                    ['+', 'Zoom in', () => zoomAt(1.25)],
                    ['−', 'Zoom out', () => zoomAt(0.8)],
                    ['Fit', 'Fit the graph', fit],
                ].map(([text, label, run]) => (
                    <button
                        key={label as string}
                        type="button"
                        aria-label={label as string}
                        title={label as string}
                        onClick={run as () => void}
                        className="h-7 min-w-7 rounded-md border border-white/15 bg-[#16263b]/90 px-2 text-xs text-neutral-100 hover:bg-[#20354b]"
                    >
                        {text as string}
                    </button>
                ))}
            </div>

            <Legend />
        </div>
    );
}

function Legend() {
    const item = 'flex items-center gap-1.5';
    return (
        <div
            aria-label="Legend"
            className="absolute bottom-2 left-2 flex max-w-[calc(100%-1rem)] flex-wrap gap-x-3 gap-y-1 rounded-md border border-white/10 bg-[#16263b]/90 px-2.5 py-1.5 text-[11px] text-neutral-300"
        >
            <span className={item}>
                <svg width="12" height="12" aria-hidden="true">
                    <circle cx="6" cy="6" r="5" fill={GRAPH_COLORS.class} />
                </svg>
                class
            </span>
            <span className={item}>
                <svg width="12" height="12" aria-hidden="true">
                    <circle cx="6" cy="6" r="4" fill={GRAPH_COLORS.attribute} />
                </svg>
                attribute
            </span>
            <span className={item}>
                <svg width="24" height="10" aria-hidden="true">
                    <line x1="1" y1="5" x2="17" y2="5" stroke={GRAPH_COLORS.edge} strokeWidth="1.5" />
                    <path d="M17,1 L23,5 L17,9 z" fill={GRAPH_COLORS.edge} />
                </svg>
                relation
            </span>
            <span className={item}>
                <svg width="24" height="10" aria-hidden="true">
                    <line
                        x1="1"
                        y1="5"
                        x2="16"
                        y2="5"
                        stroke={GRAPH_COLORS.edge}
                        strokeWidth="1.5"
                        strokeDasharray="4 3"
                    />
                    <path d="M16,1 L23,5 L16,9 z" fill={GRAPH_COLORS.surface} stroke={GRAPH_COLORS.edge} />
                </svg>
                subclass of
            </span>
            <span className={item}>
                <svg width="24" height="10" aria-hidden="true">
                    <line x1="1" y1="5" x2="17" y2="5" stroke={GRAPH_COLORS.inferred} strokeWidth="1.5" />
                    <path d="M17,1 L23,5 L17,9 z" fill={GRAPH_COLORS.inferred} />
                </svg>
                inferred
            </span>
            {(['violation', 'warning'] as const).map((s) => (
                <span key={s} className={item}>
                    <svg width="14" height="14" aria-hidden="true">
                        <circle cx="7" cy="7" r="5.5" fill="none" stroke={GRAPH_COLORS[s]} strokeWidth="2" />
                    </svg>
                    {s === 'violation' ? 'has violations' : 'has warnings'}
                </span>
            ))}
        </div>
    );
}
