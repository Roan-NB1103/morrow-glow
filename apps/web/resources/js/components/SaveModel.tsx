import { type FormEvent, useState } from 'react';

import Modal from '@/components/Modal';
import { Button } from '@/components/ui/button';
import { MODEL_NAME_MAX_CHARS } from '@/generated/defaults';
import type { Model } from '@/lib/editor';

const NAME = /^[a-z][a-z0-9_]*$/;

// Asks for the name of a new model and says what saving means.
export default function SaveModel({
    models,
    suggestion,
    saving,
    problem,
    onSave,
    onClose,
}: {
    models: Model[];
    suggestion: string;
    saving: boolean;
    /** Why the last name was refused. */
    problem: string | null;
    onSave: (name: string) => void;
    onClose: () => void;
}) {
    const [name, setName] = useState(suggestion);
    const existing = models.find((m) => m.name === name);
    const wrong =
        name !== '' && !NAME.test(name)
            ? 'Start with a lower-case letter; use only lower-case letters, digits and _.'
            : existing?.custom === false
              ? 'This is a model of the project: choose another name.'
              : null;
    const shown = wrong ?? problem;
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (name !== '' && wrong === null && !saving) onSave(name);
    };
    return (
        <Modal
            open
            title="Save as model"
            description={
                <>
                    The query becomes a dbt model: a table in <code className="font-mono text-xs">gold</code> that the
                    pipeline builds every day. Name its tables with{' '}
                    <code className="font-mono text-xs">{"{{ ref('fct_order_items') }}"}</code>, so that the pipeline
                    knows what to build first.
                </>
            }
            onClose={onClose}
        >
            <form onSubmit={submit} className="grid gap-4" noValidate>
                <div className="grid gap-1.5">
                    <label htmlFor="model-name" className="font-medium">
                        Name
                    </label>
                    <input
                        id="model-name"
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        maxLength={MODEL_NAME_MAX_CHARS}
                        autoComplete="off"
                        autoCapitalize="none"
                        spellCheck={false}
                        placeholder="daily_revenue"
                        aria-invalid={shown !== null}
                        aria-describedby="model-name-help"
                        className="h-9 rounded-md border border-input bg-background px-3 font-mono text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm"
                    />
                    <p
                        id="model-name-help"
                        role={shown === null ? undefined : 'alert'}
                        className={shown === null ? 'text-xs text-muted-foreground' : 'text-xs text-destructive'}
                    >
                        {shown ??
                            (existing === undefined
                                ? `Its table is gold.${name === '' ? '…' : name}`
                                : `You already have a model ${name}. Saving replaces its SQL.`)}
                    </p>
                </div>
                <div className="flex justify-end gap-2">
                    <Button type="button" variant="outline" size="lg" onClick={onClose}>
                        Cancel
                    </Button>
                    <Button type="submit" size="lg" disabled={name === '' || wrong !== null || saving}>
                        {saving ? 'Checking and saving…' : existing === undefined ? 'Save' : 'Replace'}
                    </Button>
                </div>
            </form>
        </Modal>
    );
}
