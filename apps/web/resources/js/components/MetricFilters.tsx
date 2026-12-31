import { type ReactNode, useEffect, useState } from 'react';

import MetricFilter, { type Values } from '@/components/MetricFilter';
import { Button } from '@/components/ui/button';
import { dimensionValues, type Filter, messageOf, namesOf, OPERATORS } from '@/lib/metrics';

// The filters of a chart or of a metric's definition: each can be changed and taken out.
export default function MetricFilters({
    dimensions,
    filters,
    onChange,
    children,
}: {
    dimensions: { name: string; label: string }[];
    filters: Filter[];
    onChange: (filters: Filter[]) => void;
    /** More buttons at the end of the row. */
    children?: ReactNode;
}) {
    const [values, setValues] = useState<Record<string, Values>>({});
    const [problem, setProblem] = useState<string | null>(null);
    /** The filter that the dialog changes, by its place; one more than there are for a new one. */
    const [editing, setEditing] = useState<number | null>(null);

    const need = (dimension: string) => {
        setProblem(null);
        if (values[dimension] !== undefined) return;
        dimensionValues(dimension)
            .then((found) => setValues((known) => ({ ...known, [dimension]: found })))
            .catch((e: unknown) => setProblem(messageOf(e)));
    };
    // The names of the keys that are there from the start.
    const filtered = [...new Set(filters.map((f) => f.dimension))].join(' ');
    useEffect(() => {
        for (const dimension of filtered.split(' ')) if (dimension !== '') need(dimension);
    }, [filtered]); // eslint-disable-line react-hooks/exhaustive-deps -- once for each dimension

    const describe = (filter: Filter) => {
        const listed = values[filter.dimension];
        const known = listed?.values ?? [];
        const names = new Map(namesOf(known).map((name, i) => [known[i].key, name]));
        const gone = listed !== undefined && !listed.truncated;
        const keys = filter.values.map(
            (key) => names.get(key) ?? (key === null ? 'No value' : gone ? `${key} (not in the data)` : key),
        );
        const label = dimensions.find((d) => d.name === filter.dimension)?.label ?? filter.dimension;
        return `${label} ${OPERATORS.find(([key]) => key === filter.operator)?.[1]} ${keys.join(', ')}`;
    };
    const set = (place: number, filter: Filter | null) => {
        const next = [...filters];
        next.splice(place, 1, ...(filter === null ? [] : [filter]));
        onChange(next);
        setEditing(null);
    };

    return (
        <>
            <div role="group" aria-label="Filters" className="flex flex-wrap items-center gap-2">
                {filters.map((filter, i) => (
                    <span key={i} className="flex max-w-full items-center rounded-md border bg-card text-sm">
                        <button
                            type="button"
                            title="Change this filter"
                            onClick={() => {
                                setEditing(i);
                                need(filter.dimension);
                            }}
                            className="min-w-0 truncate rounded-l-md px-2.5 py-1 hover:bg-accent"
                        >
                            {describe(filter)}
                        </button>
                        <button
                            type="button"
                            aria-label={`Remove the filter ${describe(filter)}`}
                            onClick={() => set(i, null)}
                            className="rounded-r-md border-l px-2 py-1 text-muted-foreground hover:bg-accent"
                        >
                            ×
                        </button>
                    </span>
                ))}
                <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={dimensions.length === 0}
                    onClick={() => {
                        setProblem(null);
                        setEditing(filters.length);
                    }}
                >
                    Add a filter
                </Button>
                {children}
            </div>
            {editing !== null && (
                <MetricFilter
                    dimensions={dimensions}
                    start={filters[editing] ?? null}
                    values={values}
                    problem={problem}
                    onNeed={need}
                    onClose={() => setEditing(null)}
                    onApply={(filter) => set(editing, filter)}
                />
            )}
        </>
    );
}
