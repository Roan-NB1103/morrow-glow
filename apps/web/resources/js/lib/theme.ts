// Dark is the brand's default; the choice of light is kept in the browser.
// app.html applies it before the page is drawn.
import { useSyncExternalStore } from 'react';

const listeners = new Set<() => void>();
const isLight = () => document.documentElement.dataset.theme === 'light';

export const useLight = () =>
    useSyncExternalStore(
        (listener) => {
            listeners.add(listener);
            return () => void listeners.delete(listener);
        },
        isLight,
        () => false,
    );

export function toggleTheme() {
    const theme = isLight() ? 'dark' : 'light';
    document.documentElement.dataset.theme = theme;
    for (const listener of listeners) listener();
    try {
        localStorage.setItem('theme', theme);
    } catch {
        // Storage may be blocked: the choice then holds for this page only.
    }
}
