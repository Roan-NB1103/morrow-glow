import { cn } from '@/lib/utils';

export const tabId = (group: string, key: string) => `${group}-tab-${key}`;
export const panelId = (group: string) => `${group}-panel`;

// A row of tabs over one panel (`panelId`); the arrow keys move between them.
export default function Tabs<Key extends string>({
    group,
    label,
    tabs,
    value,
    onChange,
}: {
    /** Prefix of the element ids. */
    group: string;
    label: string;
    tabs: [Key, string][];
    value: Key;
    onChange: (key: Key) => void;
}) {
    return (
        <div role="tablist" aria-label={label} className="flex gap-1">
            {tabs.map(([key, text], i) => (
                <button
                    key={key}
                    id={tabId(group, key)}
                    type="button"
                    role="tab"
                    aria-selected={value === key}
                    aria-controls={panelId(group)}
                    tabIndex={value === key ? 0 : -1}
                    onClick={() => onChange(key)}
                    onKeyDown={(e) => {
                        const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
                        if (step === 0) return;
                        const [next] = tabs[(i + step + tabs.length) % tabs.length];
                        onChange(next);
                        document.getElementById(tabId(group, next))?.focus();
                    }}
                    className={cn(
                        '-mb-px rounded-t-md border-b-2 px-3 py-2 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50',
                        value === key
                            ? 'border-foreground font-medium'
                            : 'border-transparent text-muted-foreground hover:text-foreground',
                    )}
                >
                    {text}
                </button>
            ))}
        </div>
    );
}
