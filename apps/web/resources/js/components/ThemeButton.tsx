import { Button } from '@/components/ui/button';
import { toggleTheme, useLight } from '@/lib/theme';

export default function ThemeButton() {
    const label = useLight() ? 'Use the dark theme' : 'Use the light theme';
    return (
        <Button variant="ghost" size="icon" aria-label={label} title={label} onClick={toggleTheme}>
            <svg viewBox="0 0 16 16" aria-hidden="true">
                <circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
                <path d="M8 1.5a6.5 6.5 0 0 1 0 13z" fill="currentColor" />
            </svg>
        </Button>
    );
}
