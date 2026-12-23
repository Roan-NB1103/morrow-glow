import { router } from '@inertiajs/react';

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
        <div className="min-h-screen bg-neutral-50 text-neutral-900">
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-200 bg-white px-6 py-4">
                <div>
                    <p className="text-sm text-neutral-500">morrow-glow</p>
                    <h1 className="text-xl font-semibold">Overview</h1>
                </div>
                <button
                    type="button"
                    onClick={() => router.reload()}
                    className="rounded-md border border-neutral-300 px-3 py-1.5 text-sm hover:bg-neutral-100"
                >
                    Refresh
                </button>
            </header>
            <main className="space-y-6 p-6">
                <p className="text-xs text-neutral-500">Source: {source}</p>
                {error !== null && (
                    <div role="alert" className="rounded-md border border-red-300 bg-red-50 p-4 text-sm">
                        <p className="font-medium">Control Plane unavailable</p>
                        <p className="mt-1 text-neutral-700">{error}</p>
                    </div>
                )}
                {overview !== null && (
                    <>
                        <section aria-labelledby="layers">
                            <h2 id="layers" className="mb-2 font-medium">
                                Tables per layer ({overview.environment})
                            </h2>
                            <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                                {overview.layers.map((layer) => (
                                    <li key={layer.name} className="rounded-md border border-neutral-200 bg-white p-4">
                                        <p className="text-sm text-neutral-500 capitalize">{layer.name}</p>
                                        <p className="text-2xl font-semibold">{layer.tables}</p>
                                    </li>
                                ))}
                            </ul>
                        </section>
                        <section aria-labelledby="runs">
                            <h2 id="runs" className="mb-2 font-medium">
                                Runs recorded
                            </h2>
                            <p className="text-sm">
                                dbt: {overview.dbt.runs} · dlt: {overview.dlt.loads} loads in {overview.dlt.pipelines}{' '}
                                pipeline(s)
                            </p>
                        </section>
                        <section aria-labelledby="problems">
                            <h2 id="problems" className="mb-2 font-medium">
                                Problems ({overview.problems.length})
                            </h2>
                            <ul className="space-y-1 text-sm">
                                {overview.problems.map((problem) => (
                                    <li key={`${problem.source}-${problem.dir}-${problem.code}`}>
                                        {problem.source} {problem.code}: {problem.message}
                                    </li>
                                ))}
                            </ul>
                        </section>
                    </>
                )}
            </main>
        </div>
    );
}
