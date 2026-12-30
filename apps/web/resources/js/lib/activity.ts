// What goes on after a page is left: the saves this tab sent, and the runs,
// which the Control Plane reports. Leaving a page stops neither.
import { useSyncExternalStore } from 'react';

import { call, type ModelId, saveModel } from '@/lib/editor';
import type { Run } from '@/lib/runs';
import { fullName } from '@/lib/sqlText';

export interface Save {
    id: number;
    model: ModelId;
    sql: string;
    status: 'saving' | 'saved' | 'failed';
    /** Why it failed. */
    problem: string | null;
}
interface State {
    saves: Save[];
    runs: Run[];
    /** Finished runs that the person closed or looked at. */
    seen: Seen;
    /** The save whose SQL the model editor shows next. */
    reopen: Save | null;
}
interface Seen {
    /** Runs that ended before this browser first looked are not news. */
    since: string;
    ids: string[];
}

const KEY = 'morrow-glow.runs-seen';
/** More than /activity lists (10, run_logs.rs): an older run is never shown again. */
const SEEN_MAX_COUNT = 50;

function readSeen(): Seen {
    const fresh = { since: new Date().toISOString(), ids: [] };
    try {
        const stored = JSON.parse(localStorage.getItem(KEY) ?? 'null') as Seen | null;
        if (stored !== null && typeof stored.since === 'string' && Array.isArray(stored.ids)) return stored;
        localStorage.setItem(KEY, JSON.stringify(fresh));
    } catch {
        // Without storage the badges last until the page is loaded again.
    }
    return fresh;
}

const EMPTY: State = { saves: [], runs: [], seen: { since: '', ids: [] }, reopen: null };
let state: State = typeof window === 'undefined' ? EMPTY : { ...EMPTY, seen: readSeen() };
const listeners = new Set<() => void>();
function change(next: Partial<State>) {
    state = { ...state, ...next };
    for (const listener of listeners) listener();
}
function subscribe(listener: () => void) {
    listeners.add(listener);
    return () => void listeners.delete(listener);
}
export const useActivity = () =>
    useSyncExternalStore(
        subscribe,
        () => state,
        () => EMPTY,
    );

let saveIds = 0;
/** Saves a model. Every page shows the state of the save until `forgetSave`. */
export function save(model: ModelId, sql: string) {
    const id = ++saveIds;
    const set = (values: Partial<Save>) =>
        change({ saves: state.saves.map((s) => (s.id === id ? { ...s, ...values } : s)) });
    // One entry for each model: the newest says what holds.
    const others = state.saves.filter((s) => s.status === 'saving' || fullName(s.model) !== fullName(model));
    change({ saves: [...others, { id, model, sql, status: 'saving', problem: null }] });
    const done = saveModel(model, sql);
    done.then(
        () => set({ status: 'saved' }),
        (e: unknown) => set({ status: 'failed', problem: e instanceof Error ? e.message : String(e) }),
    );
    return { id, done };
}
export const forgetSave = (id: number) => change({ saves: state.saves.filter((s) => s.id !== id) });
export function reopen(save: Save | null) {
    change({ reopen: save, saves: save === null ? state.saves : state.saves.filter((s) => s.id !== save.id) });
}

export async function readRuns(signal: AbortSignal) {
    const { runs } = await call<{ runs: Run[] }>('GET', '/activity', undefined, signal);
    change({ runs });
    return runs;
}
export async function cancelRun(id: string) {
    const run = await call<Run>('POST', `/activity/runs/${encodeURIComponent(id)}/cancel`, {});
    change({ runs: state.runs.map((r) => (r.id === id ? run : r)) });
    return run;
}
export function markSeen(id: string) {
    if (state.seen.ids.includes(id)) return;
    const seen = { ...state.seen, ids: [...state.seen.ids, id].slice(-SEEN_MAX_COUNT) };
    change({ seen });
    try {
        localStorage.setItem(KEY, JSON.stringify(seen));
    } catch {
        // As in readSeen.
    }
}
/** A run that ended and that nobody has looked at yet. */
export function isNews(run: Run, seen: Seen): boolean {
    const ended = run.ended_at ?? run.created_at; // a run canceled in the queue has no end
    return ended !== null && Date.parse(ended) > Date.parse(seen.since) && !seen.ids.includes(run.id);
}
