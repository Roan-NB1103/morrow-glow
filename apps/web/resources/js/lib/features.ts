// The optional features of this installation (GET /api/v1/features). One that
// `morrow-glow up` installs in the background shows its progress on every page.
import { useSyncExternalStore } from 'react';

import { call } from '@/lib/editor';

export interface Feature {
    name: 'metrics' | 'ontology';
    state: 'installed' | 'installing' | 'stopped' | 'failed' | 'not_installed';
    percent: number | null;
}

/** null until the first answer. Kept between pages, so that the menu does not jump. */
let features: Feature[] | null = null;
/** The ontology was seen being installed: its end is news until the person closes it. */
let news = false;
/** The state whose message the person put away, on every page. */
let hidden: Feature['state'] | null = null;
const listeners = new Set<() => void>();
const subscribe = (listener: () => void) => {
    listeners.add(listener);
    return () => void listeners.delete(listener);
};
const changed = () => {
    for (const listener of listeners) listener();
};

export const useFeatures = () =>
    useSyncExternalStore(
        subscribe,
        () => features,
        () => null,
    );
export const useNews = () =>
    useSyncExternalStore(
        subscribe,
        () => news,
        () => false,
    );
export const useHidden = () =>
    useSyncExternalStore(
        subscribe,
        () => hidden,
        () => null,
    );
export const find = (list: Feature[] | null, name: Feature['name']) => list?.find((f) => f.name === name);

export async function readFeatures(signal: AbortSignal) {
    const answer = await call<{ features: Feature[] }>('GET', '/features', undefined, signal);
    features = answer.features;
    if (find(features, 'ontology')?.state === 'installing') news = true;
    changed();
    return features;
}
export function hide(state: Feature['state'] | null) {
    hidden = state;
    if (state === 'installed') news = false;
    changed();
}
