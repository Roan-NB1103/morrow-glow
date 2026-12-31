import { type FormEvent, useState } from 'react';

import Modal from '@/components/Modal';
import { Button } from '@/components/ui/button';
import Waiting from '@/components/Waiting';
import {
    type Chosen,
    createChart,
    messageOf,
    type Metric,
    type MetricData,
    periodNote,
    type SavedChart,
    saveChart,
    settingsOf,
} from '@/lib/metrics';

const NAME_MAX_CHARS = 80; // as the Control Plane accepts it

// Saves a chart's choices under a name; the numbers are read again each time it is opened.
export default function SaveChart({
    metric,
    chosen,
    data,
    saved,
    onSaved,
    onClose,
}: {
    metric: Metric;
    chosen: Chosen;
    data: MetricData;
    /** The chart to change; null for a new one. */
    saved: SavedChart | null;
    onSaved: (chart: SavedChart) => void;
    onClose: () => void;
}) {
    const [name, setName] = useState(saved?.name ?? '');
    const [busy, setBusy] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);
    const submit = async (event: FormEvent) => {
        event.preventDefault();
        setBusy(true);
        setProblem(null);
        const settings = settingsOf(name.trim(), metric.name, chosen);
        try {
            onSaved(
                await (saved === null
                    ? createChart(settings)
                    : saveChart(saved.id, { ...settings, version: saved.version })),
            );
        } catch (e) {
            setProblem(messageOf(e));
            setBusy(false);
        }
    };
    return (
        <Modal
            open
            title={saved === null ? 'Save this chart' : 'Save the chart'}
            description="The choices are saved, not the numbers: opening it shows today's."
            onClose={() => !busy && onClose()}
        >
            <form className="grid gap-4" onSubmit={(event) => void submit(event)}>
                <label className="grid gap-1 font-medium">
                    Name
                    <input
                        value={name}
                        onChange={(event) => setName(event.target.value)}
                        maxLength={NAME_MAX_CHARS}
                        autoComplete="off"
                        className="h-9 rounded-md border border-input bg-background px-3 text-base font-normal outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm"
                    />
                </label>
                <p className="text-muted-foreground">Period: {periodNote(chosen.period, data)}</p>
                {problem !== null && (
                    <p role="alert" className="break-words text-destructive">
                        Not saved: {problem}
                    </p>
                )}
                {busy && <Waiting reason="pipeline" />}
                <div className="flex justify-end gap-2">
                    <Button type="button" variant="outline" size="lg" disabled={busy} onClick={onClose}>
                        Cancel
                    </Button>
                    <Button type="submit" size="lg" disabled={busy || name.trim() === ''}>
                        {busy ? 'Saving…' : 'Save'}
                    </Button>
                </div>
            </form>
        </Modal>
    );
}
