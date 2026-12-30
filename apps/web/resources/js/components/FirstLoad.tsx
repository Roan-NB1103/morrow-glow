import { Link } from '@inertiajs/react';

import type { Table } from '@/lib/editor';

/** Whether there are tables, but none is built or loaded yet, as right after the first start. */
export const nothingBuilt = (tables: Table[] | null) =>
    tables !== null && tables.length > 0 && tables.every((t) => t.columns === null);

// What to do while no table can be read yet.
export default function FirstLoad() {
    return (
        <>
            No table is built yet. Run the first load in{' '}
            <Link href="/pipelines" className="font-medium text-foreground underline underline-offset-2">
                Pipelines
            </Link>
            .
        </>
    );
}
