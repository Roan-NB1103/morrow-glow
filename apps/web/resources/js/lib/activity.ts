// What goes on after a page is left: the saves this tab sent, and the runs,
// which the Control Plane reports. Leaving a page stops neither.
import { useState, useSyncExternalStore } from 'react';

import { ApiError, call, type ModelId, type RunTarget, saveModel, startRun } from '@/lib/editor';
import { ACTIVE, type Run } from '@/lib/runs';
import { fullName } from '@/lib/sqlText';

export interface Save {
    id: number;
    model: ModelId;
    sql: string;
    /** The columns that identify one row; absent in a save of an older version of this app. */
    key?: string[] | null;
    /** unknown: no answer came, for example as the page was loaded again. */
    status: 'saving' | 'saved' | 'failed' | 'unknown';
    /** Why it failed. */
    problem: string | null;
}
/** A run that did not start after its page was left. */
export interface NotStarted {
    id: number;
    name: string;
    problem: string;
}
interface State {
    saves: Save[];
    notStarted: NotStarted[];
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
/** In the tab's own storage: the SQL of a save outlives a reload, not the tab. */
const SAVES_KEY = 'morrow-glow.saves';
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

function readSaves(): Save[] {
    try {
        const stored = JSON.parse(sessionStorage.getItem(SAVES_KEY) ?? '[]') as Save[];
        return stored.map((s) => (s.status === 'saving' ? { ...s, status: 'unknown' } : s));
    } catch {
        return [];
    }
}

const EMPTY: State = { saves: [], notStarted: [], runs: [], seen: { since: '', ids: [] }, reopen: null };
let state: State = typeof window === 'undefined' ? EMPTY : { ...EMPTY, saves: readSaves(), seen: readSeen() };
const listeners = new Set<() => void>();
function change(next: Partial<State>) {
    state = { ...state, ...next };
    if (next.saves !== undefined) {
        try {
            sessionStorage.setItem(SAVES_KEY, JSON.stringify(state.saves));
        } catch {
            // Without storage the saves last until the page is loaded again.
        }
    }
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

let ids = Math.max(0, ...state.saves.map((s) => s.id));
/** Saves a model. Every page shows the state of the save until `forgetSave`. */
export function save(model: ModelId, sql: string, key: string[] | null) {
    const id = ++ids;
    const set = (values: Partial<Save>) =>
        change({ saves: state.saves.map((s) => (s.id === id ? { ...s, ...values } : s)) });
    // The newest entry says what holds for a model; an SQL that was not saved stays.
    const others = state.saves.filter(
        (s) => fullName(s.model) !== fullName(model) || (s.status !== 'saved' && s.sql !== sql),
    );
    change({ saves: [...others, { id, model, sql, key, status: 'saving', problem: null }] });
    const done = saveModel(model, sql, key);
    done.then(
        () => set({ status: 'saved' }),
        (e: unknown) =>
            set({
                // Without a code no service answered (a lost connection, a reload): it may have been saved.
                status: e instanceof ApiError && e.code !== null ? 'failed' : 'unknown',
                problem: e instanceof Error ? e.message : String(e),
            }),
    );
    return { id, done };
}
export const forgetSave = (id: number) => change({ saves: state.saves.filter((s) => s.id !== id) });
/** The model editor opens the save's SQL, and forgets the save once it shows it. */
export const reopen = (save: Save | null) => change({ reopen: save });

/** Starts a run; every page shows it from now on. */
export async function start(key: string, target: RunTarget) {
    const run = await startRun(key, target);
    change({ runs: [run, ...state.runs.filter((r) => r.id !== run.id)] });
    return run;
}
/** For a page that was left before the start failed. */
export const reportNotStarted = (name: string, problem: string) =>
    change({ notStarted: [...state.notStarted, { id: ++ids, name, problem }] });
export const forgetNotStarted = (id: number) => change({ notStarted: state.notStarted.filter((n) => n.id !== id) });

export async function readRuns(signal: AbortSignal) {
    const { runs } = await call<{ runs: Run[] }>('GET', '/activity', undefined, signal);
    change({ runs });
    return runs;
}
export const isActive = (run: Run) => run.status === null || ACTIVE.includes(run.status);

/** Asks to stop a run; every page shows its new state. */
export async function cancelRun(id: string) {
    const run = await call<Run>('POST', `/activity/runs/${encodeURIComponent(id)}/cancel`, {});
    change({ runs: state.runs.map((r) => (r.id === id ? run : r)) });
    return run;
}

/** The Cancel button of a run: whether it was pressed, and why the run goes on. */
export function useCancel(id: string, onAnswer?: (run: Run) => void) {
    const [asked, setAsked] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);
    const cancel = async () => {
        setAsked(true);
        setProblem(null);
        try {
            const run = await cancelRun(id);
            onAnswer?.(run);
            if (isActive(run) && run.status !== 'canceling') setProblem('the run goes on. Try again.');
        } catch (e) {
            setProblem(e instanceof Error ? e.message : String(e));
        } finally {
            setAsked(false);
        }
    };
    return { cancel, asked, problem };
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
