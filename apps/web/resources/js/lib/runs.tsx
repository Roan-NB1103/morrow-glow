import { Badge } from '@/components/ui/badge';

// A run as the Control Plane's runs API answers it (GET /api/v1/runs, /api/v1/runs/{id}).
export type Status =
    | 'queued'
    | 'not_started'
    | 'managed'
    | 'starting'
    | 'started'
    | 'suspended'
    | 'success'
    | 'failure'
    | 'canceling'
    | 'canceled';
export type Trigger = 'manual' | 'command_line' | 'schedule' | 'retry' | 'other';
export interface Run {
    id: string;
    pipeline: { name: string | null; title: string | null };
    /** Full name of the saved model that ran alone, else null. */
    model: string | null;
    trigger: Trigger;
    status: Status | null;
    created_at: string | null;
    started_at: string | null;
    ended_at: string | null;
    duration_seconds: number | null;
    launched_by: string | null;
    idempotency_key: string | null;
    retry_of: string | null;
    steps_succeeded: number | null;
    steps_failed: number | null;
    materializations: number | null;
}
export const ACTIVE: Status[] = ['queued', 'not_started', 'starting', 'started', 'canceling'];
// State colours are the reserved status colours, always with a text label.
export const STATUS: Record<Status, { label: string; className: string }> = {
    queued: { label: 'Queued', className: 'border-input text-muted-foreground' },
    not_started: { label: 'Not started', className: 'border-input text-muted-foreground' },
    managed: { label: 'Managed', className: 'border-input text-muted-foreground' },
    starting: {
        label: 'Starting',
        className: 'border-running/40 bg-running/10 text-running',
    },
    started: {
        label: 'Running',
        className: 'border-running/40 bg-running/10 text-running',
    },
    suspended: {
        label: 'Suspended',
        className: 'border-warning/40 bg-warning/10 text-warning',
    },
    success: {
        label: 'Succeeded',
        className: 'border-success/40 bg-success/10 text-success',
    },
    failure: {
        label: 'Failed',
        className: 'border-destructive/40 bg-destructive/10 text-destructive',
    },
    canceling: {
        label: 'Canceling',
        className: 'border-warning/40 bg-warning/10 text-warning',
    },
    canceled: { label: 'Canceled', className: 'border-input bg-muted text-muted-foreground' },
};

export function StatusBadge({ status }: { status: Status | null }) {
    const s = status === null ? undefined : STATUS[status];
    return (
        <Badge variant="outline" className={s?.className}>
            {ACTIVE.includes(status as Status) && (
                <span aria-hidden className="size-1.5 animate-pulse rounded-full bg-current" />
            )}
            {s?.label ?? 'Unknown'}
        </Badge>
    );
}

export const TRIGGER: Record<Trigger, string> = {
    manual: 'Manual',
    command_line: 'Command line',
    schedule: 'Schedule',
    retry: 'Automatic retry',
    other: 'Other',
};

/** A run ID's first 8 characters, as Dagster's own UI shows a run. */
export function shortId(id: string): string {
    return id.slice(0, 8); // characters
}

export function time(value: string | null): string {
    if (value === null) return '—';
    return new Date(value).toLocaleString('en-GB', {
        dateStyle: 'medium',
        timeStyle: 'short',
    });
}

export function duration(run: Run): string {
    const seconds =
        run.duration_seconds ??
        (run.started_at !== null && run.ended_at === null
            ? (Date.now() - new Date(run.started_at).getTime()) / 1000 // ms to s
            : null);
    if (seconds === null) return '—';
    const m = Math.floor(seconds / 60);
    const s = Math.round(seconds % 60);
    return m > 0 ? `${m} min ${s} s` : `${s} s`;
}
