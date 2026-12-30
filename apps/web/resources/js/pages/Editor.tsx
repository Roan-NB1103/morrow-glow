import { router } from '@inertiajs/react';
import { useEffect, useRef, useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import Modal from '@/components/Modal';
import ModelRun, { type StartedRun } from '@/components/ModelRun';
import ResultChart from '@/components/ResultChart';
import ResultTable from '@/components/ResultTable';
import SaveModel from '@/components/SaveModel';
import SqlEditor, { type SqlEditorHandle } from '@/components/SqlEditor';
import { Button } from '@/components/ui/button';
import AppLayout from '@/layouts/AppLayout';
import {
    ApiError,
    deleteModel,
    elapsed,
    EXAMPLE,
    locate,
    type Model,
    type QueryResult,
    runQuery,
    saveModel,
    startRun,
} from '@/lib/editor';
import { cn } from '@/lib/utils';

interface Doc {
    id: number;
    /** new: not saved yet; own: a saved model; project: one that only opens and runs. */
    kind: 'new' | 'own' | 'project';
    name: string | null;
    /** The text as it was opened or last saved. */
    base: string;
}
type Busy = 'query' | 'save' | 'delete' | 'start' | null;
type Outcome =
    | { kind: 'result'; title: string | null; result: QueryResult; number: number }
    | { kind: 'problem'; title: string; text: string; line: number | null };
type Tab = 'table' | 'chart' | 'sql';

const TABS: [Tab, string][] = [
    ['table', 'Table'],
    ['chart', 'Chart'],
    ['sql', 'Compiled SQL'],
];
const APPLE = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.userAgent);

const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e));
const rowsOf = (n: number) => `${n.toLocaleString('en-US')} ${n === 1 ? 'row' : 'rows'}`;

function Problem({
    title,
    text,
    line,
    onGoTo,
}: {
    title: string;
    text: string;
    line: number | null;
    onGoTo: (line: number) => void;
}) {
    // The quoted line and the marker under it stay aligned; the text before wraps.
    const at = text.search(/^LINE \d+: /m);
    const [words, quote] = at < 0 ? [text, ''] : [text.slice(0, at).trimEnd(), text.slice(at)];
    return (
        <div role="alert" className="grid gap-2 rounded-lg border border-destructive/40 bg-destructive/5 p-4 text-sm">
            <div className="flex flex-wrap items-center gap-3">
                <p className="font-medium text-destructive">{title}</p>
                {line !== null && (
                    <Button size="sm" variant="outline" onClick={() => onGoTo(line)}>
                        Go to line {line}
                    </Button>
                )}
            </div>
            {words !== '' && (
                <p
                    className={cn(
                        'break-words whitespace-pre-wrap',
                        text.includes('\n') && 'font-mono text-xs leading-5',
                    )}
                >
                    {words}
                </p>
            )}
            {quote !== '' && <pre className="overflow-x-auto font-mono text-xs leading-5">{quote}</pre>}
        </div>
    );
}

function ModelGroup({
    title,
    empty,
    models,
    current,
    disabled,
    onOpen,
}: {
    title: string;
    empty: string;
    models: Model[];
    current: string | null;
    disabled: boolean;
    onOpen: (model: Model) => void;
}) {
    return (
        <section aria-label={title}>
            <h2 className="px-2 pb-1 text-xs font-medium text-muted-foreground">{title}</h2>
            {models.length === 0 && <p className="px-2 py-1 text-xs text-muted-foreground">{empty}</p>}
            <ul>
                {models.map((model) => (
                    <li key={model.name}>
                        <button
                            type="button"
                            disabled={disabled}
                            onClick={() => onOpen(model)}
                            aria-current={model.name === current}
                            title={model.name}
                            className="block w-full truncate rounded-md px-2 py-1.5 text-left font-mono text-xs hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring aria-[current=true]:bg-accent aria-[current=true]:font-semibold"
                        >
                            {model.name}
                        </button>
                    </li>
                ))}
            </ul>
        </section>
    );
}

export default function EditorPage({
    models: listed,
    error,
}: {
    models: { models: Model[] } | null;
    error: string | null;
}) {
    const [models, setModels] = useState(listed?.models ?? []);
    const [doc, setDoc] = useState<Doc>({ id: 0, kind: 'new', name: null, base: EXAMPLE });
    const [text, setText] = useState(EXAMPLE);
    const [busy, setBusy] = useState<Busy>(null);
    const [outcome, setOutcome] = useState<Outcome | null>(null);
    const [tab, setTab] = useState<Tab>('table');
    const [notice, setNotice] = useState<string | null>(null);
    const [naming, setNaming] = useState(false);
    const [nameProblem, setNameProblem] = useState<string | null>(null);
    const [deleting, setDeleting] = useState(false);
    const [deleteProblem, setDeleteProblem] = useState<string | null>(null);
    const [leaving, setLeaving] = useState<(() => void) | null>(null);
    const [started, setStarted] = useState<StartedRun | null>(null);
    const editor = useRef<SqlEditorHandle>(null);
    const results = useRef<HTMLElement>(null);
    const counter = useRef(0);
    // A start without an answer keeps its key, so that trying again cannot start a second run.
    const pending = useRef<{ target: string; key: string } | null>(null);
    const letGo = useRef(false);

    const dirty = text !== doc.base;
    const own = models.filter((m) => m.custom);
    const project = models.filter((m) => !m.custom);
    const line = outcome?.kind === 'problem' ? outcome.line : null;

    // Leaving with unsaved text: the browser's own question for a closed or
    // reloaded tab, this page's question for a link inside the app.
    useEffect(() => {
        if (!dirty) return;
        const ask = (event: BeforeUnloadEvent) => event.preventDefault();
        window.addEventListener('beforeunload', ask);
        const stop = router.on('before', (event) => {
            const { visit } = event.detail;
            if (letGo.current || visit.prefetch) return;
            event.preventDefault();
            setLeaving(() => () => {
                letGo.current = true;
                router.visit(visit.url, { method: visit.method, data: visit.data });
            });
        });
        return () => {
            window.removeEventListener('beforeunload', ask);
            stop();
        };
    }, [dirty]);

    const open = (next: Omit<Doc, 'id'>) => {
        const show = () => {
            setDoc({ ...next, id: doc.id + 1 });
            setText(next.base);
            setOutcome(null);
            setNotice(null);
        };
        if (next.name !== null && next.name === doc.name) return;
        if (dirty) setLeaving(() => show);
        else show();
    };
    const openNew = () => open({ kind: 'new', name: null, base: EXAMPLE });
    const openModel = (model: Model) =>
        open({ kind: model.custom ? 'own' : 'project', name: model.name, base: model.sql });

    const showResult = (title: string | null, result: QueryResult) =>
        setOutcome({ kind: 'result', title, result, number: ++counter.current });
    const showProblem = (title: string, e: unknown, sql: string) => {
        setOutcome({ kind: 'problem', title, ...locate(messageOf(e), sql) });
    };
    const toResults = () => results.current?.scrollIntoView({ block: 'nearest' });

    const run = async (sql: string, title: string | null = null) => {
        if (busy !== null || sql.trim() === '') return;
        setBusy('query');
        setNotice(null);
        try {
            showResult(title, await runQuery(sql));
        } catch (e) {
            showProblem(
                title === null ? 'The query did not run' : `${title} could not be read`,
                e,
                title === null ? sql : '',
            );
        } finally {
            setBusy(null);
            requestAnimationFrame(toResults);
        }
    };
    const showTable = (model: string) => {
        setTab('table');
        void run(`select * from gold.${model}`, `Table gold.${model}`);
    };

    const save = async (name: string) => {
        const sql = text;
        setBusy('save');
        setNotice(null);
        setNameProblem(null);
        try {
            const result = await saveModel(name, sql);
            setModels((old) =>
                [...old.filter((m) => m.name !== name), { name, custom: true, sql }].sort((a, b) =>
                    a.name.localeCompare(b.name),
                ),
            );
            setDoc({ id: doc.id, kind: 'own', name, base: sql });
            setNaming(false);
            setNotice(
                `Saved as ${name}. From now on the pipeline builds the table gold.${name} every day. To see it now, run the model.`,
            );
            showResult('Rows of the saved query', result);
        } catch (e) {
            if (naming && e instanceof ApiError && ['model_name_taken', 'invalid_name'].includes(e.code ?? '')) {
                setNameProblem(e.message);
            } else {
                setNaming(false);
                const refused = e instanceof ApiError && e.status >= 400 && e.status < 500; // a client error: nothing was saved
                showProblem(refused ? 'Not saved' : 'The save did not finish: save again', e, sql);
                requestAnimationFrame(toResults);
            }
        } finally {
            setBusy(null);
        }
    };

    const remove = async (name: string) => {
        setBusy('delete');
        setDeleteProblem(null);
        try {
            await deleteModel(name);
            setModels((old) => old.filter((m) => m.name !== name));
            setDeleting(false);
            setDoc({ id: doc.id + 1, kind: 'new', name: null, base: EXAMPLE });
            setText(EXAMPLE);
            setOutcome(null);
            setNotice(`The model ${name} is deleted. Its table gold.${name} stays and is no longer refreshed.`);
        } catch (e) {
            setDeleteProblem(messageOf(e));
        } finally {
            setBusy(null);
        }
    };

    const start = async (whole: boolean) => {
        if (busy !== null || doc.name === null) return;
        const model = doc.name;
        const target = whole ? '' : model;
        if (pending.current?.target !== target) pending.current = { target, key: `ed-${crypto.randomUUID()}` };
        setBusy('start');
        try {
            const answer = await startRun(pending.current.key, whole ? null : model);
            pending.current = null;
            setNotice(null);
            setStarted({ run: answer, model, whole });
        } catch (e) {
            showProblem('The run did not start', e, '');
        } finally {
            setBusy(null);
        }
    };

    const chosen = doc.name === null ? 'new' : `model:${doc.name}`;
    const choose = (value: string) => {
        const model = models.find((m) => `model:${m.name}` === value);
        if (model === undefined) openNew();
        else openModel(model);
    };

    return (
        <AppLayout title="Editor">
            {error !== null && <ControlPlaneError error={error} />}
            <div className="grid min-w-0 gap-4 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-6">
                <div className="flex items-end gap-2 lg:hidden">
                    <label className="grid min-w-0 flex-1 gap-1 text-xs text-muted-foreground">
                        Query or model
                        <select
                            value={chosen}
                            disabled={busy !== null}
                            onChange={(e) => choose(e.target.value)}
                            className="h-9 w-full rounded-md border bg-background px-2 text-base text-foreground"
                        >
                            <option value="new">New query</option>
                            <optgroup label="Your models">
                                {own.map((m) => (
                                    <option key={m.name} value={`model:${m.name}`}>
                                        {m.name}
                                    </option>
                                ))}
                            </optgroup>
                            <optgroup label="Project models">
                                {project.map((m) => (
                                    <option key={m.name} value={`model:${m.name}`}>
                                        {m.name}
                                    </option>
                                ))}
                            </optgroup>
                        </select>
                    </label>
                    <Button variant="outline" size="lg" disabled={busy !== null} onClick={openNew}>
                        New query
                    </Button>
                </div>
                <nav aria-label="Models" className="hidden content-start gap-5 lg:grid">
                    <Button variant="outline" size="lg" disabled={busy !== null} onClick={openNew}>
                        New query
                    </Button>
                    <ModelGroup
                        title="Your models"
                        empty="None yet. Save a query to make one."
                        models={own}
                        current={doc.name}
                        disabled={busy !== null}
                        onOpen={openModel}
                    />
                    <ModelGroup
                        title="Project models"
                        empty="None."
                        models={project}
                        current={doc.name}
                        disabled={busy !== null}
                        onOpen={openModel}
                    />
                </nav>

                <div className="grid min-w-0 content-start gap-4">
                    <section aria-label="Query" className="min-w-0 overflow-hidden rounded-lg border bg-card">
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b px-3 py-2">
                            <div className="flex min-w-0 flex-1 items-center gap-2 text-sm">
                                {/* On a phone the select above names it. */}
                                <span className="hidden truncate font-medium lg:inline">{doc.name ?? 'New query'}</span>
                                {doc.kind === 'project' && (
                                    <span className="shrink-0 rounded border px-1.5 text-xs text-muted-foreground">
                                        project
                                    </span>
                                )}
                                {dirty && <span className="shrink-0 text-xs text-muted-foreground">not saved</span>}
                            </div>
                            <div className="flex flex-wrap items-center gap-2">
                                {doc.kind === 'own' && (
                                    <Button
                                        variant="ghost"
                                        size="lg"
                                        disabled={busy !== null}
                                        onClick={() => setDeleting(true)}
                                    >
                                        Delete
                                    </Button>
                                )}
                                <Button
                                    variant="outline"
                                    size="lg"
                                    disabled={busy !== null || text.trim() === '' || (doc.kind === 'own' && !dirty)}
                                    onClick={() => {
                                        if (doc.kind === 'own' && doc.name !== null) void save(doc.name);
                                        else {
                                            setNameProblem(null);
                                            setNaming(true);
                                        }
                                    }}
                                >
                                    {busy === 'save' ? 'Saving…' : doc.kind === 'own' ? 'Save' : 'Save as model'}
                                </Button>
                                <Button
                                    size="lg"
                                    disabled={busy !== null || text.trim() === ''}
                                    aria-keyshortcuts="Control+Enter Meta+Enter"
                                    onClick={() => void run(text)}
                                >
                                    {busy === 'query' ? 'Running…' : 'Run'}
                                    <kbd aria-hidden className="hidden font-sans text-xs opacity-70 md:inline">
                                        {APPLE ? '⌘↵' : 'Ctrl+↵'}
                                    </kbd>
                                </Button>
                            </div>
                        </div>
                        <SqlEditor
                            ref={editor}
                            documentId={doc.id}
                            initial={doc.base}
                            tables={models.map((m) => m.name)}
                            problemLine={line}
                            onChange={setText}
                            onRun={() => void run(text)}
                        />
                        <p className="border-t px-3 py-2 text-xs text-muted-foreground">
                            {doc.kind === 'project'
                                ? 'A model of the project: run it, or save a changed copy under another name.'
                                : 'Any single SELECT runs, and it only reads. To save it as a model, name its tables with ref().'}
                        </p>
                    </section>

                    {notice !== null && (
                        <p role="status" className="rounded-lg border bg-card px-4 py-3 text-sm">
                            {notice}
                        </p>
                    )}
                    {doc.kind === 'own' && (
                        <div className="flex flex-wrap items-center gap-2">
                            <Button
                                variant="outline"
                                size="lg"
                                disabled={busy !== null}
                                onClick={() => void start(false)}
                            >
                                Run this model
                            </Button>
                            <Button
                                variant="outline"
                                size="lg"
                                disabled={busy !== null}
                                onClick={() => void start(true)}
                            >
                                Run the whole pipeline
                            </Button>
                            <span className="text-xs text-muted-foreground">
                                {dirty
                                    ? 'A run builds the saved version, without your changes.'
                                    : `Built every day with the pipeline, as gold.${doc.name}.`}
                            </span>
                        </div>
                    )}
                    {started !== null && (
                        <ModelRun
                            key={started.run.id}
                            started={started}
                            onSuccess={(model) => {
                                if (doc.name === model && busy === null) showTable(model);
                            }}
                            onShow={showTable}
                            onDismiss={() => setStarted(null)}
                        />
                    )}

                    <section ref={results} aria-label="Result" aria-busy={busy === 'query'} className="min-w-0">
                        {outcome === null && (
                            <p className="rounded-lg border border-dashed px-4 py-10 text-center text-sm text-muted-foreground">
                                {busy === 'query' ? 'Running…' : 'Run the query to see its rows here.'}
                            </p>
                        )}
                        {outcome?.kind === 'problem' && (
                            <Problem
                                title={outcome.title}
                                text={outcome.text}
                                line={outcome.line}
                                onGoTo={(n) => editor.current?.goTo(n)}
                            />
                        )}
                        {outcome?.kind === 'result' && (
                            <div
                                className={cn(
                                    'grid min-w-0 gap-3 rounded-lg border bg-card p-3 transition-opacity md:p-4',
                                    busy === 'query' && 'opacity-60',
                                )}
                            >
                                <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-2 border-b">
                                    <div role="tablist" aria-label="Result view" className="flex gap-1">
                                        {TABS.map(([key, label], i) => (
                                            <button
                                                key={key}
                                                id={`result-tab-${key}`}
                                                type="button"
                                                role="tab"
                                                aria-selected={tab === key}
                                                aria-controls="result-panel"
                                                tabIndex={tab === key ? 0 : -1}
                                                onClick={() => setTab(key)}
                                                onKeyDown={(e) => {
                                                    const step =
                                                        e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
                                                    if (step === 0) return;
                                                    const [next] = TABS[(i + step + TABS.length) % TABS.length];
                                                    setTab(next);
                                                    document.getElementById(`result-tab-${next}`)?.focus();
                                                }}
                                                className={cn(
                                                    '-mb-px border-b-2 px-3 py-2 text-sm',
                                                    tab === key
                                                        ? 'border-foreground font-medium'
                                                        : 'border-transparent text-muted-foreground hover:text-foreground',
                                                )}
                                            >
                                                {label}
                                            </button>
                                        ))}
                                    </div>
                                    <p role="status" className="pb-2 text-xs text-muted-foreground tabular-nums">
                                        {outcome.title !== null && `${outcome.title} · `}
                                        {outcome.result.truncated
                                            ? `first ${rowsOf(outcome.result.rows.length)}`
                                            : rowsOf(outcome.result.rows.length)}{' '}
                                        · {elapsed(outcome.result.elapsed_ms)}
                                    </p>
                                </div>
                                <div id="result-panel" role="tabpanel" aria-labelledby={`result-tab-${tab}`}>
                                    {tab === 'table' && <ResultTable result={outcome.result} />}
                                    {tab === 'chart' && (
                                        <ResultChart
                                            // The chosen columns stay while a query returns the same ones.
                                            key={JSON.stringify(outcome.result.columns)}
                                            result={outcome.result}
                                        />
                                    )}
                                    {tab === 'sql' && (
                                        <pre className="max-h-[28rem] overflow-auto rounded-md border bg-muted/40 p-3 font-mono text-xs leading-5">
                                            {outcome.result.compiled_sql}
                                        </pre>
                                    )}
                                </div>
                            </div>
                        )}
                    </section>
                </div>
            </div>

            {naming && (
                <SaveModel
                    models={models}
                    suggestion={doc.kind === 'project' ? `my_${doc.name}` : ''}
                    saving={busy === 'save'}
                    problem={nameProblem}
                    onSave={(name) => void save(name)}
                    onClose={() => busy !== 'save' && setNaming(false)}
                />
            )}
            <Modal
                open={deleting}
                title={`Delete the model ${doc.name}?`}
                description={`The pipeline stops building it, and its SQL is removed. The table gold.${doc.name} stays with the rows it has now.`}
                onClose={() => busy !== 'delete' && setDeleting(false)}
            >
                {deleteProblem !== null && (
                    <p role="alert" className="font-mono text-xs whitespace-pre-wrap text-destructive">
                        {deleteProblem}
                    </p>
                )}
                <div className="flex justify-end gap-2">
                    <Button variant="outline" size="lg" onClick={() => setDeleting(false)}>
                        Cancel
                    </Button>
                    <Button
                        variant="destructive"
                        size="lg"
                        disabled={busy !== null}
                        onClick={() => doc.name !== null && void remove(doc.name)}
                    >
                        {busy === 'delete' ? 'Deleting…' : 'Delete model'}
                    </Button>
                </div>
            </Modal>
            <Modal
                open={leaving !== null}
                title="Leave without saving?"
                description="Your changes to this SQL are not saved and will be lost."
                onClose={() => setLeaving(null)}
            >
                <div className="flex justify-end gap-2">
                    <Button variant="outline" size="lg" onClick={() => setLeaving(null)}>
                        Keep editing
                    </Button>
                    <Button
                        variant="destructive"
                        size="lg"
                        onClick={() => {
                            leaving?.();
                            setLeaving(null);
                        }}
                    >
                        Discard changes
                    </Button>
                </div>
            </Modal>
        </AppLayout>
    );
}
