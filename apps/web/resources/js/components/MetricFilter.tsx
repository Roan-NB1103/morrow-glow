import { useState } from 'react';

import Modal from '@/components/Modal';
import { Button } from '@/components/ui/button';
import { type Filter, type Key, type Metric, namesOf, type Operator, type Value } from '@/lib/metrics';

export interface Values {
    values: Value[];
    truncated: boolean;
}
export const OPERATORS: [Operator, string][] = [
    ['any_of', 'is any of'],
    ['none_of', 'is none of'],
];
/** As the Control Plane accepts them. */
const VALUES_MAX_COUNT = 100;
/** A list this long gets a search field. */
const SEARCH_FROM = 12;
const FIELD = 'h-9 w-full min-w-0 rounded-md border bg-background px-2 text-sm text-foreground';

// Chooses the values that a dimension must have, or must not have.
export default function MetricFilter({
    metric,
    start,
    values,
    problem,
    onNeed,
    onClose,
    onApply,
}: {
    metric: Metric;
    /** The filter to change; null for a new one. */
    start: Filter | null;
    /** The values of each dimension, as far as they are loaded. */
    values: Record<string, Values>;
    problem: string | null;
    onNeed: (dimension: string) => void;
    onClose: () => void;
    onApply: (filter: Filter) => void;
}) {
    const [dimension, setDimension] = useState(start?.dimension ?? '');
    const [operator, setOperator] = useState<Operator>(start?.operator ?? 'any_of');
    const [chosen, setChosen] = useState<Key[]>(start?.values ?? []);
    const [search, setSearch] = useState('');
    const listed = dimension === '' ? undefined : values[dimension];
    const known = new Set(listed?.values.map(({ key }) => key));
    // What was chosen before and is not listed stays in sight, to be taken out.
    const gone = (start?.dimension === dimension ? start.values : []).filter((key) => !known.has(key));
    const options = [...(listed?.values ?? []), ...gone.map((key) => ({ key, label: `${key} (not in the list)` }))];
    const names = namesOf(options);
    const wanted = search.trim().toLowerCase();
    const toggle = (key: Key) =>
        setChosen(chosen.includes(key) ? chosen.filter((other) => other !== key) : [...chosen, key]);

    return (
        <Modal
            open
            title={start === null ? 'Add a filter' : 'Change the filter'}
            description="Only rows that fit every filter count, in the total too."
            onClose={onClose}
        >
            <form
                className="grid gap-4"
                onSubmit={(event) => {
                    event.preventDefault();
                    onApply({ dimension, operator, values: chosen });
                }}
            >
                <div className="grid grid-cols-2 gap-3">
                    <label className="grid gap-1 text-xs text-muted-foreground">
                        Dimension
                        <select
                            className={FIELD}
                            value={dimension}
                            onChange={(event) => {
                                setDimension(event.target.value);
                                setChosen([]);
                                setSearch('');
                                onNeed(event.target.value);
                            }}
                        >
                            <option value="" disabled>
                                Choose one
                            </option>
                            {metric.dimensions.map((d) => (
                                <option key={d.name} value={d.name}>
                                    {d.label}
                                </option>
                            ))}
                        </select>
                    </label>
                    <label className="grid gap-1 text-xs text-muted-foreground">
                        Condition
                        <select
                            className={FIELD}
                            value={operator}
                            onChange={(event) => setOperator(event.target.value as Operator)}
                        >
                            {OPERATORS.map(([key, text]) => (
                                <option key={key} value={key}>
                                    {text}
                                </option>
                            ))}
                        </select>
                    </label>
                </div>
                {problem !== null && (
                    <p role="alert" className="text-destructive">
                        {problem}
                    </p>
                )}
                {dimension !== '' && listed === undefined && problem === null && (
                    <p role="status" className="text-muted-foreground">
                        Loading the values…
                    </p>
                )}
                {listed !== undefined && (
                    <fieldset className="grid min-w-0 gap-2">
                        <legend className="mb-1 text-xs text-muted-foreground">Values</legend>
                        {listed.values.length >= SEARCH_FROM && (
                            <input
                                type="search"
                                aria-label="Search the values"
                                placeholder="Search"
                                className={FIELD}
                                value={search}
                                onChange={(event) => setSearch(event.target.value)}
                            />
                        )}
                        <ul className="max-h-60 overflow-y-auto rounded-md border p-1">
                            {options.map(({ key }, i) =>
                                names[i].toLowerCase().includes(wanted) ? (
                                    <li key={key ?? 'none'}>
                                        <label className="flex min-h-8 items-center gap-2 rounded px-2 hover:bg-accent">
                                            <input
                                                type="checkbox"
                                                checked={chosen.includes(key)}
                                                onChange={() => toggle(key)}
                                            />
                                            <span className={key === null ? 'text-muted-foreground italic' : ''}>
                                                {names[i]}
                                            </span>
                                        </label>
                                    </li>
                                ) : null,
                            )}
                        </ul>
                        {listed.truncated && (
                            <p className="text-xs text-muted-foreground">
                                Only the first {listed.values.length - 1} values are listed.
                            </p>
                        )}
                        {chosen.length > VALUES_MAX_COUNT && (
                            <p role="alert" className="text-xs text-destructive">
                                A filter takes at most {VALUES_MAX_COUNT} values.
                            </p>
                        )}
                    </fieldset>
                )}
                <div className="flex justify-end gap-2">
                    <Button type="button" variant="outline" onClick={onClose}>
                        Cancel
                    </Button>
                    <Button type="submit" disabled={chosen.length === 0 || chosen.length > VALUES_MAX_COUNT}>
                        Apply
                    </Button>
                </div>
            </form>
        </Modal>
    );
}
