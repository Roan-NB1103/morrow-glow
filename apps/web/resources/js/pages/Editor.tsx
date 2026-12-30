import { router } from '@inertiajs/react';
import { useEffect, useRef, useState } from 'react';

import ControlPlaneError from '@/components/ControlPlaneError';
import Drawer from '@/components/Drawer';
import FirstLoad, { nothingBuilt } from '@/components/FirstLoad';
import Hints, { type Hint } from '@/components/Hints';
import Modal from '@/components/Modal';
import ModelRun, { type StartedRun } from '@/components/ModelRun';
import ResultChart from '@/components/ResultChart';
import ResultTable from '@/components/ResultTable';
import RowsCheck from '@/components/RowsCheck';
import SaveModel from '@/components/SaveModel';
import SqlEditor, { type SqlEditorHandle } from '@/components/SqlEditor';
import TableBrowser from '@/components/TableBrowser';
import TableNames from '@/components/TableNames';
import Tabs, { panelId, tabId } from '@/components/Tabs';
import { Button } from '@/components/ui/button';
import Waiting from '@/components/Waiting';
import AppLayout from '@/layouts/AppLayout';
import {
    ApiError,
    deleteModel,
    draftModel,
    elapsed,
    handedSql,
    handOver,
    locate,
    type Model,
    type ModelId,
    type QueryResult,
    READS_BRONZE,
    runQuery,
    type SavePlan,
    type Table,
    type Warning,
} from '@/lib/editor';
import {
    createdTable,
    differences,
    exampleTable,
    firstRows,
    fullName,
    namesBronze,
    starter,
    writtenTable,
} from '@/lib/sqlText';
import { forgetSave, reopen, reportNotStarted, save as sendSave, start as startRun, useActivity } from '@/lib/activity';
import { cn } from '@/lib/utils';

/** Refusals of a save that the dialog shows at its name, and at its key. */
const NAME_CODES = ['model_name_taken', 'invalid_name', 'invalid_schema'];
const KEY_CODES = ['invalid_key', 'key_not_unique'];

interface Doc {
    id: number;
    /** new: not saved yet; own: a saved model; project: one that only opens and runs. */
    kind: 'new' | 'own' | 'project';
    model: ModelId | null;
    /** The text as it was opened or last saved. */
    base: string;
    /** What the editor shows first, if that is not `base`: an SQL whose save failed. */
    draft?: string;
    /** The columns that identify one row: as saved, or as proposed or last tried. */
    key?: string[] | null;
    /** The name that the draft proposes. */
    suggestion?: string;
}
/** check: a run that a save needs first. */
type Busy = 'query' | 'check' | 'save' | 'delete' | 'start' | 'draft' | null;
type Outcome =
    | { kind: 'result'; title: string | null; result: QueryResult; number: number }
    | { kind: 'problem'; title: string; text: string; line: number | null };
type Tab = 'table' | 'chart' | 'sql';

const TABS: [Tab, string][] = [
    ['table', 'Table'],
    ['chart', 'Chart'],
    ['sql', 'Compiled SQL'],
];
type List = 'tables' | 'models';
const LISTS: [List, string][] = [
    ['tables', 'Tables'],
    ['models', 'dbt models'],
];
const MODELS_ARE =
    'The dbt definitions (SQL) that make the silver and gold tables. You can change and delete your own.';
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
    /** Full name of the open model. */
    current: string | null;
    disabled: boolean;
    onOpen: (model: Model) => void;
}) {
    return (
        <section aria-label={title}>
            <h3 className="px-2 pb-1 text-xs font-semibold">{title}</h3>
            {models.length === 0 && <p className="px-2 py-1 text-xs text-muted-foreground">{empty}</p>}
            <ul>
                {models.map((model) => {
                    const name = fullName(model);
                    return (
                        <li key={name}>
                            <button
                                type="button"
                                disabled={disabled}
                                onClick={() => onOpen(model)}
                                aria-current={name === current}
                                title={model.problem === null ? name : `${name}: ${model.problem}`}
                                className="flex min-h-8 w-full items-center gap-2 rounded-md px-2 text-left text-xs outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring aria-[current=true]:bg-accent aria-[current=true]:font-semibold"
                            >
                                <span className="min-w-0 flex-1 truncate font-mono">
                                    <span className="text-muted-foreground">{model.schema}.</span>
                                    {model.name}
                                </span>
                                {model.problem !== null && (
                                    <span className="shrink-0 rounded border border-destructive/40 px-1 text-[0.6875rem] leading-4 font-normal text-destructive">
                                        left out
                                    </span>
                                )}
                            </button>
                        </li>
                    );
                })}
            </ul>
        </section>
    );
}

const byName = (a: ModelId, b: ModelId) => fullName(a).localeCompare(fullName(b));

export default function EditorPage({
    models: listed,
    error,
    tables: listedTables,
    tables_error,
}: {
    models: { models: Model[] } | null;
    error: string | null;
    tables: { tables: Table[] } | null;
    tables_error: string | null;
}) {
    const [models, setModels] = useState(listed?.models ?? []);
    const [tables, setTables] = useState(listedTables?.tables ?? null);
    const [doc, setDoc] = useState<Doc>(() => ({
        id: 0,
        kind: 'new',
        model: null,
        base: handedSql() ?? starter(tables ?? []),
    }));
    const [text, setText] = useState(doc.base);
    const [busy, setBusy] = useState<Busy>(null);
    const [outcome, setOutcome] = useState<Outcome | null>(null);
    const [tab, setTab] = useState<Tab>('table');
    const [hints, setHints] = useState<Hint[]>([]);
    const [list, setList] = useState<List>('tables');
    const [browsing, setBrowsing] = useState(false);
    const [notice, setNotice] = useState<string | null>(null);
    /** The last text that ran, and how it would be saved. */
    const [checked, setChecked] = useState<{ sql: string; plan: SavePlan } | null>(null);
    const [naming, setNaming] = useState(false);
    const [nameProblem, setNameProblem] = useState<string | null>(null);
    const [keyProblem, setKeyProblem] = useState<string | null>(null);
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
    const latest = useRef(text);
    latest.current = text;
    const hintIds = useRef(0);
    const inserted = useRef(false);
    /** The save that this page waits for, and its text. */
    const [saveId, setSaveId] = useState<number | null>(null);
    const saving = useRef<string | null>(null);
    const here = useRef(true);
    useEffect(() => {
        here.current = true;
        handOver(null);
        return () => {
            here.current = false;
        };
    }, []);
    const activity = useActivity();

    // The lists are read again after a save, a delete or a run. While one
    // cannot be read, the last one stays.
    useEffect(() => {
        if (listed !== null) setModels(listed.models);
    }, [listed]);
    useEffect(() => {
        if (listedTables !== null) setTables(listedTables.tables);
    }, [listedTables]);
    const refresh = () => router.reload({ only: ['models', 'error', 'tables', 'tables_error'] });

    // The browser's Back button shows the lists as they were: after the first
    // load they would still say that nothing is built.
    const unbuilt = nothingBuilt(tables);
    useEffect(() => {
        if (unbuilt) refresh();
    }, []); // eslint-disable-line react-hooks/exhaustive-deps -- once, when the page opens

    const name = doc.model === null ? null : fullName(doc.model);
    const saved = models.find((m) => fullName(m) === name);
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
            if (saving.current === latest.current) return; // the save goes on, and keeps the text if it fails
            if (letGo.current || visit.prefetch || visit.only.length > 0) return; // `only`: refresh()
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

    const open = (next: Omit<Doc, 'id'>, then?: () => void, typed = false) => {
        const show = () => {
            setDoc({ ...next, id: doc.id + 1 });
            setText(next.draft ?? next.base);
            setOutcome(null);
            setNotice(null);
            setHints([]);
            setChecked(null);
            then?.();
        };
        if (next.draft === undefined && next.model !== null && fullName(next.model) === name) return then?.();
        if (dirty || typed) setLeaving(() => show);
        else show();
    };
    const openNew = () => open({ kind: 'new', model: null, base: starter(tables ?? []) });
    const openModel = (model: Model) =>
        open({
            kind: model.custom ? 'own' : 'project',
            model: { schema: model.schema, name: model.name },
            base: model.sql,
            key: model.key,
        });
    // A save that ended after its page was left, opened from the activity bar.
    const again = activity.reopen;
    useEffect(() => {
        if (again === null || busy !== null) return;
        reopen(null);
        // Until the SQL is shown the bar keeps it: the person may choose to go on with the text here.
        const shown = () => forgetSave(again.id);
        const { model, sql, key } = again;
        if (again.status === 'saved') return open({ kind: 'own', model, base: sql, key }, shown);
        const kept = own.find((m) => fullName(m) === fullName(model));
        open(
            kept === undefined
                ? { kind: 'new', model: null, base: '', draft: sql, key }
                : { kind: 'own', model, base: kept.sql, draft: sql, key },
            shown,
        );
    }, [again, busy]); // eslint-disable-line react-hooks/exhaustive-deps -- once for each save
    const savedElsewhere = activity.saves.filter((s) => s.id !== saveId && s.status === 'saved').length;
    useEffect(() => {
        if (savedElsewhere > 0) refresh();
    }, [savedElsewhere]); // eslint-disable-line react-hooks/exhaustive-deps -- when one more is saved
    const query = (table: Table) => {
        setBrowsing(false);
        const base = firstRows(table);
        open({ kind: 'new', model: null, base }, () => {
            setTab('table');
            void run(base);
        });
    };
    /** SQL that makes a Silver table of a Bronze one, in a new query. */
    const draft = async (table: Table) => {
        if (busy !== null) return;
        setBrowsing(false);
        setBusy('draft');
        const source = fullName(table);
        const before = text;
        try {
            const made = await draftModel(source);
            const same = made.project_table === null ? '' : ` The project already makes ${made.project_table} from it.`;
            const cautions = made.warnings.map((w) => ` ${w.message}`).join('');
            const draft = { kind: 'new' as const, model: null, base: made.sql, key: made.key, suggestion: made.name };
            const told = () =>
                setNotice(
                    `A draft of silver.${made.name}: the newest version of each ${made.key.join(', ')}, ${rowsOf(made.rows)} from the ${made.bronze_rows.toLocaleString('en-US')} of ${source}.${same}${cautions} Run it, change what you need, then save it as a model.`,
                );
            // What was typed while the draft was made is not replaced without a question.
            open(draft, told, latest.current !== before);
        } catch (e) {
            showProblem(`No draft from ${source}`, e, '');
        } finally {
            setBusy(null);
        }
    };
    const insert = (sql: string) => {
        editor.current?.insert(sql);
        inserted.current = true;
        setBrowsing(false);
    };

    const showResult = (title: string | null, result: QueryResult) =>
        setOutcome({ kind: 'result', title, result, number: ++counter.current });
    const showProblem = (title: string, e: unknown, sql: string) => {
        setOutcome({ kind: 'problem', title, ...locate(messageOf(e), sql) });
    };
    const showHints = (sent: string, all: Warning[]) => {
        // A step from bronze to silver is there to read bronze: its rows are checked at the save.
        const step = createdTable(sent)?.schema === 'silver';
        const warnings = step ? all.filter((w) => w.code !== READS_BRONZE) : all;
        const numbered = warnings.map((w) => ({ ...w, id: ++hintIds.current }));
        const placed = editor.current?.mark(sent, numbered) ?? [];
        setHints(numbered.map((w) => ({ ...w, placed: placed.includes(w.id) })));
    };
    const toResults = () => results.current?.scrollIntoView({ block: 'nearest' });

    /** `title` names a table that the page itself reads; `toSave` opens the save dialog after the run. */
    const run = async (sql: string, title: string | null = null, toSave = false) => {
        if (busy !== null || sql.trim() === '') return;
        setBusy(toSave ? 'check' : 'query');
        setNotice(null);
        try {
            const result = await runQuery(sql);
            showResult(title, result);
            // The table of a model is read by a query of this page, not by the text in the editor.
            if (title === null) {
                showHints(sql, result.warnings);
                setChecked({ sql, plan: result.model });
                if (toSave && latest.current === sql) askName();
                else if (toSave) setNotice('The SQL changed while it was checked. Save it again.');
            }
        } catch (e) {
            showProblem(
                title === null
                    ? toSave
                        ? 'Not saved: the query did not run'
                        : 'The query did not run'
                    : `${title} could not be read`,
                e,
                title === null ? sql : '',
            );
        } finally {
            setBusy(null);
            requestAnimationFrame(toResults);
        }
    };
    const askName = () => {
        setNameProblem(null);
        setKeyProblem(null);
        setNaming(true);
    };
    // The dialog says what saving this text gives, so the text has to have run.
    const saveAs = () => (checked?.sql === text ? askName() : void run(text, null, true));
    const showTable = (model: string) => {
        const [schema, table] = model.split('.'); // a model's schema and name hold no dot
        setTab('table');
        void run(`select * from ${writtenTable({ schema, name: table })}`, `Table ${model}`);
    };

    const save = async (model: ModelId, key: string[] | null) => {
        const sql = text;
        setBusy('save');
        setNotice(null);
        setNameProblem(null);
        setKeyProblem(null);
        const sent = sendSave(model, sql, key);
        setDoc((now) => ({ ...now, key })); // the dialog proposes it again
        saving.current = sql;
        setSaveId(sent.id);
        let askKey = false;
        try {
            const { depends_on, key: savedKey, check, ...result } = await sent.done;
            if (!here.current) return; // the activity bar of the next page says it
            const { schema, name: called } = model;
            const same = (m: ModelId) => m.schema === schema && m.name === called;
            setModels((old) =>
                [
                    ...old.filter((m) => !same(m)),
                    { schema, name: called, custom: true, sql, depends_on, problem: null, key: savedKey, check },
                ].sort((a, b) => Number(a.custom) - Number(b.custom) || byName(a, b)),
            );
            setDoc((now) => (now.id === doc.id ? { id: doc.id, kind: 'own', model, base: sql, key } : now));
            setNaming(false);
            setNotice(
                `Saved as ${fullName(model)}. A run of the pipeline builds this table. To see it now, run the model.`,
            );
            showResult('Rows of the saved query', result);
            showHints(sql, result.warnings);
            refresh();
        } catch (e) {
            if (!here.current) return;
            if (naming && e instanceof ApiError && [...NAME_CODES, ...KEY_CODES].includes(e.code ?? '')) {
                (KEY_CODES.includes(e.code ?? '') ? setKeyProblem : setNameProblem)(e.message);
                setNaming(true); // it may have been closed meanwhile
            } else if (e instanceof ApiError && e.code === 'key_required') {
                askKey = true; // the saved model read no bronze table before this change
            } else {
                setNaming(false);
                const refused = e instanceof ApiError && e.status >= 400 && e.status < 500; // a client error: nothing was saved
                // Without a code the Control Plane gave no answer: the save may have happened.
                const unknown = !(e instanceof ApiError) || e.code === null;
                showProblem(
                    refused
                        ? 'Not saved'
                        : unknown
                          ? 'It is not known whether the save finished: save again'
                          : 'The save did not finish: save again',
                    e,
                    sql,
                );
                requestAnimationFrame(toResults);
            }
        } finally {
            if (here.current) {
                saving.current = null;
                forgetSave(sent.id); // this page has said how it ended
                setSaveId(null);
                setBusy(null);
            }
        }
        if (askKey) void run(sql, null, true);
    };

    const remove = async (model: ModelId) => {
        const full = fullName(model);
        setBusy('delete');
        setDeleteProblem(null);
        try {
            await deleteModel(model);
            setModels((old) => old.filter((m) => fullName(m) !== full));
            setDeleting(false);
            const base = starter(tables ?? []);
            setDoc({ id: doc.id + 1, kind: 'new', model: null, base });
            setText(base);
            setOutcome(null);
            setHints([]);
            setChecked(null);
            setNotice(`The model ${full} is deleted. Its table stays and is no longer refreshed.`);
            refresh();
        } catch (e) {
            setDeleteProblem(messageOf(e));
        } finally {
            setBusy(null);
        }
    };

    const start = async (whole: boolean) => {
        if (busy !== null || name === null) return;
        const model = name;
        const target = whole ? '' : model;
        if (pending.current?.target !== target) pending.current = { target, key: `ed-${crypto.randomUUID()}` };
        setBusy('start');
        try {
            const answer = await startRun(pending.current.key, whole ? {} : { model });
            pending.current = null;
            setNotice(null);
            setStarted({ run: answer, model, whole });
        } catch (e) {
            if (!here.current) return reportNotStarted(whole ? 'the whole pipeline' : model, messageOf(e));
            showProblem('The run did not start', e, '');
        } finally {
            setBusy(null);
        }
    };

    const chosen = name === null ? 'new' : `model:${name}`;
    const choose = (value: string) => {
        const model = models.find((m) => `model:${fullName(m)}` === value);
        if (model === undefined) openNew();
        else openModel(model);
    };

    const option = (m: Model) => (
        <option key={fullName(m)} value={`model:${fullName(m)}`}>
            {fullName(m)}
            {m.problem !== null && ' (left out)'}
        </option>
    );
    const browser = (
        <TableBrowser
            tables={tables}
            error={tables_error}
            busy={busy !== null}
            onInsert={insert}
            onQuery={query}
            onDraft={(table) => void draft(table)}
        />
    );
    // The project's own Silver table of the same Bronze table, to compare with.
    const source = saved?.depends_on.find(namesBronze);
    const other = project.find((m) => m.schema === 'silver' && source !== undefined && m.depends_on.includes(source));
    const built = (model: ModelId | undefined) =>
        model === undefined
            ? undefined
            : tables?.find((t) => t.schema === model.schema && t.name === model.name && t.columns !== null);
    const [mine, theirs] = [built(saved), built(other)];
    const comparison = mine === undefined || theirs === undefined ? null : differences(mine, theirs);
    const readable = exampleTable(tables ?? []);
    const example = readable === undefined ? 'schema.table' : writtenTable(readable);
    const running = busy === 'query' || busy === 'check';

    return (
        <AppLayout title="Model editor" shownRun={started?.run.id ?? null} shownSave={saveId}>
            {error !== null && <ControlPlaneError error={error} />}
            <div className="grid min-w-0 gap-4 lg:grid-cols-[15rem_minmax(0,1fr)] xl:grid-cols-[18rem_minmax(0,1fr)] lg:gap-6">
                <div className="flex flex-wrap items-end gap-2 lg:hidden">
                    <label className="grid min-w-0 flex-1 gap-1 text-xs text-muted-foreground">
                        Query or dbt model
                        <select
                            value={chosen}
                            disabled={busy !== null}
                            onChange={(e) => choose(e.target.value)}
                            className="h-9 w-full rounded-md border bg-background px-2 text-base text-foreground"
                        >
                            <option value="new">New query</option>
                            <optgroup label="Your models">{own.map(option)}</optgroup>
                            <optgroup label="Project models">{project.map(option)}</optgroup>
                        </select>
                    </label>
                    <Button
                        variant="outline"
                        size="lg"
                        onClick={() => {
                            inserted.current = false;
                            setBrowsing(true);
                        }}
                    >
                        Tables
                    </Button>
                    <Button variant="outline" size="lg" disabled={busy !== null} onClick={openNew}>
                        New
                        <span className="sr-only"> query</span>
                    </Button>
                    <p className="w-full text-xs text-muted-foreground">dbt models: {MODELS_ARE}</p>
                </div>
                <div className="hidden lg:sticky lg:top-6 lg:flex lg:max-h-[calc(100dvh-3rem)] lg:flex-col lg:gap-3 lg:self-start">
                    <Button variant="outline" size="lg" disabled={busy !== null} onClick={openNew}>
                        New query
                    </Button>
                    <div className="flex min-h-0 flex-col rounded-lg border bg-card">
                        <div className="border-b px-2 pt-1">
                            <Tabs group="lists" label="Lists" tabs={LISTS} value={list} onChange={setList} />
                        </div>
                        <div
                            id={panelId('lists')}
                            role="tabpanel"
                            aria-labelledby={tabId('lists', list)}
                            className="flex min-h-0 flex-col p-2"
                        >
                            {list === 'tables' ? (
                                browser
                            ) : (
                                <div className="grid min-h-0 grid-cols-1 content-start gap-4 overflow-y-auto py-1">
                                    <p className="px-2 text-xs text-muted-foreground">{MODELS_ARE}</p>
                                    <ModelGroup
                                        title="Your models"
                                        empty="None yet. Save a query to make one."
                                        models={own}
                                        current={name}
                                        disabled={busy !== null}
                                        onOpen={openModel}
                                    />
                                    <ModelGroup
                                        title="Project models"
                                        empty="None."
                                        models={project}
                                        current={name}
                                        disabled={busy !== null}
                                        onOpen={openModel}
                                    />
                                </div>
                            )}
                        </div>
                    </div>
                </div>

                <div className="grid min-w-0 content-start gap-4">
                    <section aria-label="Query" className="min-w-0 overflow-hidden rounded-lg border bg-card">
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b px-3 py-2">
                            <div className="flex min-w-0 flex-1 items-center gap-2 text-sm">
                                {/* On a phone the select above names it. */}
                                <span className="hidden truncate font-medium lg:inline">{name ?? 'New query'}</span>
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
                                        const key = doc.key ?? null;
                                        if (doc.kind === 'own' && doc.model !== null) void save(doc.model, key);
                                        else saveAs();
                                    }}
                                >
                                    {busy === 'save'
                                        ? 'Saving…'
                                        : busy === 'check'
                                          ? 'Checking…'
                                          : doc.kind === 'own'
                                            ? 'Save'
                                            : 'Save as model'}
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
                            initial={doc.draft ?? doc.base}
                            tables={tables ?? []}
                            problemLine={line}
                            onChange={setText}
                            // A hint goes when the text at its place changes.
                            onHints={(ids) => setHints((old) => old.filter((h) => !h.placed || ids.includes(h.id)))}
                            onRun={() => void run(text)}
                        />
                        <p className="border-t px-3 py-2 text-xs text-muted-foreground">
                            {doc.kind === 'project' ? (
                                saved?.depends_on.some(namesBronze) ? (
                                    'A model of the project: read it or run it. A copy of it cannot be saved. For your own table, open its bronze table in the list and choose New Silver table.'
                                ) : (
                                    'A model of the project: run it, or save a changed copy under another name.'
                                )
                            ) : (
                                <>
                                    Write tables with their schema, for example{' '}
                                    <code className="inline-block max-w-full font-mono break-words text-foreground">
                                        {example}
                                    </code>
                                    . Any single SELECT runs, and it only reads. Saved, it becomes a table that the
                                    pipeline builds: a query on one bronze table a silver one, a query on silver or gold
                                    a gold one.
                                </>
                            )}
                        </p>
                    </section>

                    {notice !== null && (
                        <p role="status" className="rounded-lg border bg-card px-4 py-3 text-sm">
                            {notice}
                        </p>
                    )}
                    {saved !== undefined && saved.problem !== null && (
                        <div
                            role="alert"
                            className="grid gap-1 rounded-lg border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm"
                        >
                            <p className="font-medium text-destructive">The pipeline leaves this model out</p>
                            <p className="break-words whitespace-pre-wrap">{saved.problem}</p>
                            <p className="text-muted-foreground">Correct the SQL and save it again.</p>
                        </div>
                    )}
                    {saved !== undefined && (
                        <p className="text-sm break-words text-muted-foreground">
                            {saved.depends_on.length === 0 ? (
                                'Reads no other table.'
                            ) : (
                                <>
                                    Depends on <TableNames names={saved.depends_on} />
                                </>
                            )}
                        </p>
                    )}
                    {doc.kind === 'own' && saved?.check != null && source !== undefined && (
                        <RowsCheck
                            check={saved.check}
                            keyColumns={saved.key ?? []}
                            source={source}
                            other={other === undefined ? null : fullName(other)}
                            onKey={busy === null ? saveAs : null}
                            onCompare={
                                busy === null && comparison !== null
                                    ? () => {
                                          open({ kind: 'new', model: null, base: comparison }, () => {
                                              setTab('table');
                                              void run(comparison);
                                          });
                                      }
                                    : null
                            }
                        />
                    )}
                    {doc.kind === 'own' && (
                        <div className="flex flex-wrap items-center gap-2">
                            <Button
                                variant="outline"
                                size="lg"
                                disabled={busy !== null || (saved !== undefined && saved.problem !== null)}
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
                                    : saved?.problem == null
                                      ? 'Built in every run of the pipeline.'
                                      : 'Not built until it is corrected.'}
                            </span>
                        </div>
                    )}
                    {started !== null && (
                        <ModelRun
                            key={started.run.id}
                            started={started}
                            onSuccess={(model) => {
                                refresh();
                                if (name === model && busy === null) showTable(model);
                            }}
                            onShow={showTable}
                            onDismiss={() => setStarted(null)}
                        />
                    )}

                    {hints.length > 0 && (
                        <Hints
                            hints={hints}
                            tables={tables ?? []}
                            onWrite={(texts) => {
                                editor.current?.replace(texts);
                                if (hints.some((h) => h.code === READS_BRONZE && texts.has(h.id))) {
                                    setNotice('The Silver table is written in. Run the query again for its numbers.');
                                }
                                if (hints.every((h) => texts.has(h.id))) editor.current?.focus();
                            }}
                            onShow={(id) => editor.current?.goToMark(id)}
                        />
                    )}
                    {busy !== null && !naming && !deleting && <Waiting key={busy} reason={busy} />}

                    <section ref={results} aria-label="Result" aria-busy={running} className="min-w-0">
                        {(outcome === null || (unbuilt && outcome.kind === 'problem')) && (
                            <p
                                className={cn(
                                    'rounded-lg border border-dashed px-4 text-center text-sm text-muted-foreground',
                                    outcome === null ? 'py-10' : 'mb-4 py-3',
                                )}
                            >
                                {running ? 'Running…' : unbuilt ? <FirstLoad /> : 'Run the query to see its rows here.'}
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
                                    'grid min-w-0 grid-cols-1 gap-3 rounded-lg border bg-card p-3 transition-opacity md:p-4',
                                    running && 'opacity-60',
                                )}
                            >
                                <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-2 border-b">
                                    <Tabs
                                        group="result"
                                        label="Result view"
                                        tabs={TABS}
                                        value={tab}
                                        onChange={setTab}
                                    />
                                    <p role="status" className="pb-2 text-xs text-muted-foreground tabular-nums">
                                        {outcome.title !== null && `${outcome.title} · `}
                                        {outcome.result.truncated
                                            ? `first ${rowsOf(outcome.result.rows.length)}`
                                            : rowsOf(outcome.result.rows.length)}{' '}
                                        · {elapsed(outcome.result.elapsed_ms)}
                                    </p>
                                </div>
                                <div id={panelId('result')} role="tabpanel" aria-labelledby={tabId('result', tab)}>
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

            <Drawer
                open={browsing}
                title="Tables"
                onClose={() => setBrowsing(false)}
                finalFocus={() => (inserted.current && editor.current?.element()) || true}
            >
                {browser}
            </Drawer>
            {naming && checked !== null && (
                <SaveModel
                    models={models}
                    sql={checked.sql}
                    plan={checked.plan}
                    suggestion={
                        doc.kind === 'own' && doc.model !== null
                            ? doc.model.name
                            : doc.kind === 'project' && doc.model !== null
                              ? `${doc.model.name}_copy`
                              : (doc.suggestion ?? '')
                    }
                    chosenKey={doc.key ?? null}
                    saving={busy === 'save'}
                    problem={nameProblem}
                    keyProblem={keyProblem}
                    onSave={(model, key) => void save(model, key)}
                    onClose={() => setNaming(false)}
                />
            )}
            <Modal
                open={deleting}
                title={`Delete the model ${name}?`}
                description={`The pipeline stops building it, and its SQL is removed. The table ${name} stays with the rows it has now.`}
                onClose={() => busy !== 'delete' && setDeleting(false)}
            >
                {deleteProblem !== null && (
                    <p role="alert" className="font-mono text-xs whitespace-pre-wrap text-destructive">
                        {deleteProblem}
                    </p>
                )}
                {busy === 'delete' && <Waiting reason="delete" />}
                <div className="flex justify-end gap-2">
                    <Button variant="outline" size="lg" disabled={busy === 'delete'} onClick={() => setDeleting(false)}>
                        Cancel
                    </Button>
                    <Button
                        variant="destructive"
                        size="lg"
                        disabled={busy !== null}
                        onClick={() => doc.model !== null && void remove(doc.model)}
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
