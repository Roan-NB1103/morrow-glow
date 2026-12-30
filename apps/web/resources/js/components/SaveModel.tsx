import { type FormEvent, useState } from 'react';

import Modal from '@/components/Modal';
import { Button } from '@/components/ui/button';
import Waiting from '@/components/Waiting';
import { MODEL_NAME_MAX_CHARS } from '@/generated/defaults';
import type { Model, ModelId } from '@/lib/editor';
import { createdTable, fullName } from '@/lib/sqlText';

const NAME = /^[a-z][a-z0-9_]*$/;
/** The schemas that hold models, and what belongs there. Bronze holds loaded data (ADR-0024). */
const SCHEMAS: [string, string][] = [
    ['silver', 'Cleaned and joined data that other tables build on.'],
    ['gold', 'Finished tables that reports and people read.'],
];

// Asks for the schema and the name of a new model and says what saving means.
export default function SaveModel({
    models,
    sql,
    suggestion,
    saving,
    problem,
    onSave,
    onClose,
}: {
    models: Model[];
    sql: string;
    suggestion: string;
    saving: boolean;
    /** Why the last schema and name were refused. */
    problem: string | null;
    onSave: (model: ModelId) => void;
    onClose: () => void;
}) {
    const [created] = useState(() => createdTable(sql));
    // Only the SQL itself fills the schema in: nothing is assumed from a name.
    const [schema, setSchema] = useState(SCHEMAS.find(([key]) => key === created?.schema)?.[0] ?? null);
    const [name, setName] = useState(created?.name ?? suggestion);
    const existing = models.find((m) => m.name === name && m.schema === schema);
    const elsewhere = models.find((m) => m.name === name && m.schema !== schema);

    const inText = created === null ? null : [created.schema, created.name].filter((part) => part !== null).join('.');
    const differs =
        created !== null &&
        ((name !== '' && created.name !== name) ||
            (schema !== null && created.schema !== null && created.schema !== schema));
    const wrong =
        name !== '' && !NAME.test(name)
            ? 'Start with a lower-case letter; use only lower-case letters, digits and _.'
            : existing?.custom === false
              ? `${fullName(existing)} is a model of the project: choose another name or schema.`
              : differs
                ? `The SQL creates the table ${inText}: use the same name and schema here, or change the SQL.`
                : null;
    const shown = wrong ?? problem;
    const help = () => {
        if (schema === null) return 'Choose a schema and a name.';
        if (name === '') return `Its table is ${schema}.…`;
        if (existing !== undefined) return `You already have a model ${schema}.${name}. Saving replaces its SQL.`;
        const other = elsewhere === undefined ? '' : ` It is another table than ${fullName(elsewhere)}.`;
        return `Its table is ${schema}.${name}.${other}`;
    };
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (schema !== null && name !== '' && wrong === null && !saving) onSave({ schema, name });
    };
    return (
        <Modal
            open
            title="Save as model"
            description="The query becomes a dbt model: a table that the pipeline builds every day, after the tables that the query reads."
            onClose={onClose}
        >
            <form onSubmit={submit} className="grid gap-4" noValidate>
                <fieldset className="grid gap-2">
                    <legend className="mb-1.5 font-medium">Schema</legend>
                    {SCHEMAS.map(([key, use]) => (
                        <label
                            key={key}
                            className="flex cursor-pointer items-start gap-3 rounded-md border border-input px-3 py-2 has-checked:border-foreground has-checked:bg-accent has-focus-visible:ring-3 has-focus-visible:ring-ring/50"
                        >
                            <input
                                type="radio"
                                name="model-schema"
                                value={key}
                                checked={schema === key}
                                onChange={() => setSchema(key)}
                                className="mt-1 accent-foreground outline-none"
                            />
                            <span className="grid">
                                <span className="font-mono">{key}</span>
                                <span className="text-xs text-muted-foreground">{use}</span>
                            </span>
                        </label>
                    ))}
                </fieldset>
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
                        {shown ?? help()}
                    </p>
                </div>
                {saving && <Waiting reason="save" />}
                <div className="flex justify-end gap-2">
                    <Button type="button" variant="outline" size="lg" disabled={saving} onClick={onClose}>
                        Cancel
                    </Button>
                    <Button
                        type="submit"
                        size="lg"
                        disabled={schema === null || name === '' || wrong !== null || saving}
                    >
                        {saving ? 'Checking and saving…' : existing === undefined ? 'Save' : 'Replace'}
                    </Button>
                </div>
            </form>
        </Modal>
    );
}
