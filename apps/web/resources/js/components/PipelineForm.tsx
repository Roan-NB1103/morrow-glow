import { type FormEvent, useEffect, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import Waiting from '@/components/Waiting';
import { MODEL_NAME_MAX_CHARS } from '@/generated/defaults';
import { type PipelineTables, savePipeline, type Table } from '@/lib/editor';
import { fullName, isBronze } from '@/lib/sqlText';

const NAME = /^[a-z][a-z0-9_]*$/;

function Choice({
    checked,
    label,
    help,
    onChange,
}: {
    checked: boolean;
    label: string;
    help: string;
    onChange: (checked: boolean) => void;
}) {
    return (
        <label className="flex items-start gap-2">
            <input
                type="checkbox"
                checked={checked}
                onChange={(e) => onChange(e.target.checked)}
                className="mt-1 shrink-0"
            />
            <span>
                <span className="font-medium">{label}</span>
                <span className="block text-xs text-muted-foreground">{help}</span>
            </span>
        </label>
    );
}

// A pipeline is a name and the tables that it brings up to date (ADR-0026).
// What those tables read is worked out at each run, so the form asks for the
// targets only.
export default function PipelineForm({
    name: fixed,
    taken = [],
    tables,
    start,
    onSaved,
    onCancel,
}: {
    /** null for a new pipeline: the form asks for the name. */
    name: string | null;
    /** Names that a new pipeline cannot have. */
    taken?: string[];
    tables: Table[];
    start: PipelineTables;
    onSaved: (name: string) => void;
    onCancel: () => void;
}) {
    const [name, setName] = useState(fixed ?? '');
    const [chosen, setChosen] = useState(start.tables);
    const [upstream, setUpstream] = useState(start.include_upstream);
    const [load, setLoad] = useState(start.load_new_data);
    const [saving, setSaving] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);

    const offered = tables.filter((t) => !isBronze(t.schema));
    const names = offered.map(fullName);
    // A table that is gone stays visible, so that it can be taken out.
    const gone = start.tables.filter((t) => !names.includes(t));
    const schemas = [...new Set(offered.map((t) => t.schema))];
    const toggle = (table: string, on: boolean) =>
        setChosen((now) => (on ? [...now, table] : now.filter((t) => t !== table)));
    const wrongName =
        name !== '' && !NAME.test(name)
            ? 'Start with a lower-case letter; use only lower-case letters, digits and _.'
            : taken.includes(name)
              ? `There is already a pipeline ${name}. Choose another name, or change that one on its page.`
              : null;
    const ready = name !== '' && wrongName === null && chosen.length > 0 && !saving;

    // An answer that comes after the page was left changes nothing on the next one.
    const here = useRef(true);
    useEffect(() => {
        here.current = true;
        return () => {
            here.current = false;
        };
    }, []);
    const submit = async (event: FormEvent) => {
        event.preventDefault();
        if (!ready) return;
        setSaving(true);
        setProblem(null);
        try {
            await savePipeline(name, { tables: chosen, include_upstream: upstream, load_new_data: load });
            if (here.current) onSaved(name);
        } catch (e) {
            setProblem(e instanceof Error ? e.message : String(e));
            setSaving(false);
        }
    };
    const box = (table: string, note: string | null) => (
        <label key={table} className="flex min-h-7 items-center gap-2 pointer-coarse:min-h-11">
            <input type="checkbox" checked={chosen.includes(table)} onChange={(e) => toggle(table, e.target.checked)} />
            <span className="min-w-0 truncate font-mono text-xs">{table}</span>
            {note !== null && <span className="shrink-0 text-xs text-muted-foreground">{note}</span>}
        </label>
    );
    return (
        <form onSubmit={(e) => void submit(e)} className="grid max-w-3xl grid-cols-1 gap-6 text-sm" noValidate>
            {fixed === null && (
                <div className="grid gap-1.5">
                    <label htmlFor="pipeline-name" className="font-medium">
                        Name
                    </label>
                    <input
                        id="pipeline-name"
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        maxLength={MODEL_NAME_MAX_CHARS}
                        autoComplete="off"
                        autoCapitalize="none"
                        spellCheck={false}
                        placeholder="store_reports"
                        aria-invalid={wrongName !== null}
                        aria-describedby={wrongName === null ? undefined : 'pipeline-name-problem'}
                        className="h-9 max-w-sm rounded-md border border-input bg-background px-3 font-mono text-base outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm"
                    />
                    {wrongName !== null && (
                        <p id="pipeline-name-problem" role="alert" className="text-xs text-destructive">
                            {wrongName}
                        </p>
                    )}
                </div>
            )}
            <fieldset className="grid grid-cols-1 gap-3">
                <legend className="mb-1 font-medium">Tables to bring up to date</legend>
                {schemas.map((schema) => (
                    <div key={schema} className="grid grid-cols-1 gap-1">
                        <p className="text-xs font-medium text-muted-foreground">{schema}</p>
                        <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
                            {offered
                                .filter((t) => t.schema === schema)
                                .map((t) => box(fullName(t), t.kind === 'saved' ? 'yours' : null))}
                        </div>
                    </div>
                ))}
                {gone.length > 0 && (
                    <div className="grid grid-cols-1 gap-1">
                        <p className="text-xs font-medium text-destructive">No longer there: take them out</p>
                        {gone.map((t) => box(t, null))}
                    </div>
                )}
            </fieldset>
            <div className="grid grid-cols-1 gap-3">
                <Choice
                    checked={upstream}
                    onChange={setUpstream}
                    label="Also build the tables that they read"
                    help="Without this, the tables that they read are used as they are now."
                />
                <Choice
                    checked={load}
                    onChange={setLoad}
                    label="Load new data first"
                    help="Loads all bronze tables from the sources. Without this, the data that is loaded now is used."
                />
                <label className="flex items-start gap-2 text-muted-foreground opacity-60">
                    <input type="checkbox" disabled checked={false} readOnly className="mt-1 shrink-0" />
                    <span>
                        <span className="font-medium">Run on a schedule</span>
                        <span className="block text-xs">Planned for v1.0.0</span>
                    </span>
                </label>
            </div>
            {problem !== null && (
                <p role="alert" className="break-words whitespace-pre-wrap text-destructive">
                    Not saved: {problem}
                </p>
            )}
            {saving && <Waiting reason="pipeline" />}
            <div className="flex flex-wrap items-center gap-2">
                <Button type="submit" size="lg" disabled={!ready}>
                    {saving ? 'Saving…' : 'Save pipeline'}
                </Button>
                <Button type="button" variant="outline" size="lg" disabled={saving} onClick={onCancel}>
                    Cancel
                </Button>
                {chosen.length === 0 && (
                    <span className="text-xs text-muted-foreground">Choose at least one table.</span>
                )}
            </div>
        </form>
    );
}
