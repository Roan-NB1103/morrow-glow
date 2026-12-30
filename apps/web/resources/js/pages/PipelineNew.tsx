import { router } from '@inertiajs/react';

import ControlPlaneError from '@/components/ControlPlaneError';
import PipelineForm from '@/components/PipelineForm';
import AppLayout from '@/layouts/AppLayout';
import type { Table } from '@/lib/editor';

export default function PipelineNew({
    tables,
    tables_error: error,
    taken,
}: {
    tables: { tables: Table[] } | null;
    tables_error: string | null;
    /** The names of the pipelines that exist. */
    taken: string[];
}) {
    return (
        <AppLayout title="New pipeline">
            <p className="max-w-3xl text-sm text-muted-foreground">
                A pipeline builds the tables that you choose, in the right order, and tests them. The retail daily load
                stays as it is and still builds every table.
            </p>
            {error !== null && <ControlPlaneError error={error} />}
            {tables !== null && (
                <PipelineForm
                    name={null}
                    taken={taken}
                    tables={tables.tables}
                    start={{ tables: [], include_upstream: true, load_new_data: false }}
                    onSaved={(name) => router.visit(`/pipelines/${name}`)}
                    onCancel={() => router.visit('/pipelines')}
                />
            )}
        </AppLayout>
    );
}
