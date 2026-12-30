import { type FormEvent, useState } from 'react';

import Modal from '@/components/Modal';
import TableNames from '@/components/TableNames';
import { Button } from '@/components/ui/button';
import Waiting from '@/components/Waiting';
import { MODEL_NAME_MAX_CHARS } from '@/generated/defaults';
import type { Model, ModelId, SavePlan } from '@/lib/editor';
import { createdTable, fullName } from '@/lib/sqlText';

const NAME = /^[a-z][a-z0-9_]*$/;
/** The schema of joined and cleaned steps; such a table is written with this name in the SQL (ADR-0024). */
const SILVER = 'silver';

// Asks for the name of a new model and says what saving gives: the schema and
// the tables it reads come from the service's answer to this SQL. When the SQL
// cannot be saved, the dialog says why instead.
export default function SaveModel({
    models,
    sql,
    plan,
    suggestion,
    chosenKey,
    saving,
    problem,
    keyProblem,
    onSave,
    onClose,
}: {
    models: Model[];
    sql: string;
    /** The service's answer for this SQL. */
    plan: SavePlan;
    suggestion: string;
    /** The key of the saved model or of the last try. */
    chosenKey: string[] | null;
    saving: boolean;
    /** Why the last name was refused. */
    problem: string | null;
    /** Why the last key was refused. */
    keyProblem: string | null;
    onSave: (model: ModelId, key: string[] | null) => void;
    onClose: () => void;
}) {
    const [created] = useState(() => createdTable(sql));
    const { schema, depends_on: reads } = plan;
    const [name, setName] = useState(created?.name ?? suggestion);
    const [key, setKey] = useState(() => {
        const kept = (chosenKey ?? []).filter((column) => plan.key_columns.includes(column));
        return kept.length > 0 ? kept : plan.key_columns.slice(0, 1);
    });
    const noKey = plan.key_required && key.length === 0;
    if (plan.problem !== null) {
        return (
            <Modal
                open
                title="This SQL cannot be saved as a model"
                description={<p className="break-words whitespace-pre-wrap text-foreground">{plan.problem}</p>}
                onClose={onClose}
            >
                <p className="text-muted-foreground">You can still run it. Change the SQL to save it.</p>
                <div className="flex justify-end">
                    <Button type="button" variant="outline" size="lg" onClick={onClose}>
                        Back to the SQL
                    </Button>
                </div>
            </Modal>
        );
    }
    const existing = models.find((m) => m.name === name && m.schema === schema);
    const elsewhere = models.find((m) => m.name === name && m.schema !== schema);
    const wrong =
        name !== '' && !NAME.test(name)
            ? 'Start with a lower-case letter; use only lower-case letters, digits and _.'
            : existing?.custom === false
              ? `${fullName(existing)} is a model of the project: choose another name.`
              : created !== null && name !== '' && created.name !== name
                ? `The SQL creates the table ${created.name}: use the same name here, or change the SQL.`
                : null;
    const shown = wrong ?? problem;
    // A step between Silver tables may belong to Silver; what reads Gold cannot.
    const step =
        schema !== SILVER &&
        created?.schema == null &&
        reads.length > 0 &&
        reads.every((table) => table.startsWith(`${SILVER}.`));
    const submit = (event: FormEvent) => {
        event.preventDefault();
        if (name !== '' && wrong === null && !noKey && !saving)
            onSave({ schema, name }, plan.key_required ? key : null);
    };
    return (
        <Modal
            open
            title="Save as model"
            description="The query becomes a dbt model: a table that every run of the pipeline builds, after the tables that the query reads."
            onClose={onClose}
        >
            <form onSubmit={submit} className="grid grid-cols-1 gap-4" noValidate>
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
                        aria-describedby={shown === null ? 'model-name-result' : 'model-name-problem model-name-result'}
                        className="h-9 rounded-md border border-input bg-background px-3 font-mono text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm"
                    />
                    {shown !== null && (
                        <p id="model-name-problem" role="alert" className="text-xs break-words text-destructive">
                            {shown}
                        </p>
                    )}
                </div>
                <div className="grid grid-cols-1 gap-1.5 rounded-md border bg-muted/40 px-3 py-2">
                    <p id="model-name-result" className="break-words">
                        {name === '' || wrong !== null ? 'Saved in' : 'Saved as'}{' '}
                        <span className="font-mono text-xs">
                            {name === '' || wrong !== null ? schema : `${schema}.${name}`}
                        </span>
                        .{' '}
                        {reads.length === 0 ? (
                            'Reads no table.'
                        ) : (
                            <>
                                Reads <TableNames names={reads} />.
                            </>
                        )}
                    </p>
                    {wrong === null && existing !== undefined && (
                        <p className="text-xs text-muted-foreground">
                            You already have this model. Saving replaces its SQL.
                        </p>
                    )}
                    {wrong === null && existing === undefined && elsewhere !== undefined && (
                        <p className="text-xs text-muted-foreground">It is another table than {fullName(elsewhere)}.</p>
                    )}
                </div>
                {plan.key_required && (
                    <fieldset
                        className="grid grid-cols-1 gap-1.5"
                        aria-describedby={keyProblem === null ? 'model-key-help' : 'model-key-problem model-key-help'}
                    >
                        <legend className="mb-1 font-medium">Key: the columns that identify one row</legend>
                        <p id="model-key-help" className="text-xs text-muted-foreground">
                            Bronze holds every version of a row. The save is refused when a key has more than one row,
                            and every run checks it again.
                        </p>
                        <div className="grid max-h-40 grid-cols-1 gap-1 overflow-y-auto rounded-md border px-3 py-2 sm:grid-cols-2">
                            {plan.key_columns.map((column) => (
                                <label key={column} className="flex min-h-6 items-center gap-2">
                                    <input
                                        type="checkbox"
                                        checked={key.includes(column)}
                                        onChange={(e) =>
                                            setKey(
                                                // In the order of the result's columns.
                                                plan.key_columns.filter((c) =>
                                                    c === column ? e.target.checked : key.includes(c),
                                                ),
                                            )
                                        }
                                    />
                                    <span className="min-w-0 truncate font-mono text-xs">{column}</span>
                                </label>
                            ))}
                        </div>
                        {keyProblem !== null && (
                            <p
                                id="model-key-problem"
                                role="alert"
                                className="text-xs break-words whitespace-pre-wrap text-destructive"
                            >
                                {keyProblem}
                            </p>
                        )}
                        {noKey && (
                            <p role="alert" className="text-xs text-destructive">
                                Choose at least one column.
                            </p>
                        )}
                    </fieldset>
                )}
                {step && (
                    <p className="text-xs break-words text-muted-foreground">
                        Only a step for other tables? Start the SQL with this line:
                        <code className="mt-1 block font-mono text-foreground">
                            create table {SILVER}.{name === '' || wrong !== null ? 'name' : name} as
                        </code>
                    </p>
                )}
                {saving && <Waiting reason="save" />}
                <div className="flex justify-end gap-2">
                    <Button type="button" variant="outline" size="lg" onClick={onClose}>
                        {saving ? 'Close and keep saving' : 'Cancel'}
                    </Button>
                    <Button type="submit" size="lg" disabled={name === '' || wrong !== null || noKey || saving}>
                        {saving ? 'Checking and saving…' : existing === undefined ? 'Save' : 'Replace'}
                    </Button>
                </div>
            </form>
        </Modal>
    );
}
